## This class will be used for linking and displaying of results from evaluators, onto the interface
## Have to import http.server in order get the file from the UI into a python program
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs
import sys
from pathlib import Path
from CV_class import CV
from dbHandler import dbHandler

# These files import cvpipe from the repo root; make that work no matter
# which directory the server is started from.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cvpipe.extract import IngestError
from cvpipe.pipeline import ingest
from cvpipe.council.member import CouncilMember, MEMBERS_DIR
from cvpipe.council.aggregate import aggregate
from pathlib import Path
from getFile import getFile
import webbrowser
from cvpipe.council import cache 
from cvpipe.council.rubric import RUBRIC_VERSION
from cvpipe.annotate import annotate_pdf
#For rewriter 
from cvpipe.council.providers import GroqProvider
from cvpipe.rewriter import rewrite_cv, save_as_pdf, closed_loop
from cvpipe.council.providers import GroqProvider, load_env_file

import os
class webLink:
    
    #Constructor just links the html page and a default score to the object 
    #Sets up the evaluator
    def __init__(self):
        self.db = dbHandler()
        self.js = str(Path(__file__).parent / "score.js")  # next to the html, not the cwd
        self.score=0
        #Each string in th roster refers to an individual council member
        self.roster = ("ats_screener", "hiring_manager", "technical_assessor", "editor", "sceptic")
        self.members = [CouncilMember.from_file(MEMBERS_DIR / f"{mid}.yaml") for mid in self.roster]
        #Extracts weight profiles of each member
        self.weights = {m.config.member_id: m.config.weights for m in self.members}
        #model for rewriting 
        #The rewriting is expensive so a limit must be set for the output 
        self.rewriter = GroqProvider(model_id="qwen/qwen3.8-27b", max_tokens=900, reasoning_effort="none")
        load_env_file(str(Path(__file__).resolve().parents[1]/".env"))
    
    #Runs the actual evaluation using the 5 council members
    def evaluate(self, cv):
        cvPath = cv.filePath
        jobPath = getattr(cv, "jobPath", None)
        #Handles the cleaning of PDF into json using pipeline
        doc, feat = ingest(cvPath, doc_kind="cv")
        #Safe Guard: Prevents the council from running on nothing.
        MIN_CV_CHARS = 100
        if (len(doc.clean_text.strip()) < MIN_CV_CHARS):
            raise ValueError("Could not read this CV, Please upload a text based CV")
        #IF the job Listing is given
        job = None 

        if (jobPath is not None):
            job, jfeat = ingest(jobPath, doc_kind="job")
        #Verdicts = each members scores, Weights = remember each members priotites 
        jobId = job.doc_id if job is not None else None
        verdicts = []
        #Caching copied from the score_council class
        for member in self.members:
            key = cache.cache_key(
                doc_id=doc.doc_id,
                member_id=member.config.member_id,
                member_version=member.config.member_version,
                rubric_version=RUBRIC_VERSION,
                provider_identity=member.provider.identity(),
                job_id=jobId,
            )
            v = cache.get(key)
            if v is None:
                v = member.score(doc, job)
                if not v.abstained:
                    cache.put(key, v)
            verdicts.append(v)
        
        #Need to inspect scores before returning
        docID = doc.doc_id
        council = aggregate(docID, verdicts, self.weights, jobId)
        cv.verdict = council

        #annotations
        annotated = None
        try:
            outdir= Path(__file__).parent / "out" / "annotated"
            stem = Path(cv.filePath).stem
            hash = doc.doc_id[:8]
            name = f"{stem}_{hash}_annotated.pdf"
            outPath = outdir / name
            annotate_pdf(cv.filePath, council, outPath, max_score=5, hidden=doc.hidden_text)
            annotated = f"/out/annotated/{name}"
        except Exception as e:
            print("ANNOTATION FAILED: " + str(e))

        cv.annotatedPath = annotated
        cv.setScore(council.score_out_of_10)

        unread = "[unreadable]" in doc.clean_text
        hasCjk = any("CJK" in w for w in doc.warnings)
        cv.canRewrite = (council.score_out_of_10 < 5) and not unread and not hasCjk

        #Metadata forUI: Warnings + confidence signal
        cv.warnings = doc.warnings
        cv.confidence = council.confidence
        cv.dispersion = council.dispersion
        cv.criterionDispersion = council.criterion_dispersion

        if cv.ID is None: 
            cv.ID = self.db.findHighestID() + 1
        self.db.addCV(cv.ID, cv.score)
        return cv
    
    
    #For batch processing 
    def rank(self, cvs):
        results = []
        skipped = []
        for cv in cvs:
            try: 
                cv = self.evaluate(cv)
                results.append(cv)
            except (ValueError, IngestError) as e:
                print(f"Skipping {cv.filePath}: {e}")
                skipped.append(cv.filePath)
        results.sort(key=lambda c: c.getScore(), reverse=True)
        return results
    
    #Rewriting 
    def rewrite(self, cv):
        if getattr(cv, "verdict", None) is None:
            cv = self.evaluate(cv)
        #New closed loop method needs the roster 
        rosterStr= ",".join(self.roster)
        #dest
        outDir = Path(__file__).parent / "out" / "rewrite"
        result = closed_loop(cv_path=cv.filePath, roster=rosterStr, rewrite_provider=self.rewriter, out_dir=outDir, initial_verdict=getattr(cv, "verdict", None), job_path=getattr(cv, "jobPath", None))

        #safeGuard
        if not result: 
            return {"error": "Rewrite could not be compiled - the model output was truncated. Try again"}

        #URL the browser uses to request the files from 
        base = "/out/rewrite/"
        return{"changes": result["changes"], "Markdown": result["revised_markdown"], "initialScore": result["initial_verdict"].score_out_of_10, 
               "finalScore": result["final_verdict"].score_out_of_10, "diagnosedPDF": base + result["red_pen_path"].name, "rewrittenPDF": base + result["clean_pdf_path"].name, "verifiedPDF": base + result["green_pen_path"].name}

    
    #This method is a helper for the next method, allowing for the changing of the html file.
    #At this stage, you MUST use this method to edit the score attribute, before using the next method for the actual update
    def updateScore(self, nScore:float) -> None: 
        self.score = nScore

    #Allows for the editing of the score on the html page 
    def displayScore(self):
        #Opens file, and allows for read + writing
        with open(self.js, "w") as f:
            f.write(f"const score = {self.score};") 


    #Retrieves the json from the TestCases
    #Retunrs the file path
    def retrieveJson(self, filename):
        fileDir = Path(__file__).parent
        foldDir = fileDir/"Storage"
        filePath = foldDir/filename
        return filePath
    
    #Will start up the HTTP server from getFIle
    def createServer(self):
        host = "localhost"
        port =8080
        #Injects a webLink object into the placeholder in getFile
        getFile.evaluator = self
        #Forces the CWD to be this folder, just to avoid possible bugs later on 
        tFile = Path(__file__)
        folder = tFile.parent
        os.chdir(folder)
        server = HTTPServer((host,port), getFile)
        print(f"Active and Listening on {host}, port:{port} (cntrl c to stop)")
        #Opens the UI 
        webbrowser.open(f"http://{host}:{port}/webInterface.html")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
            print("Server has shutdown successfully")
    
#Used to just test the retrieveJson method    
def test_retrieve():
    test = webLink()
    path = test.retrieveJson("PATRICK MARAIS.json")
    print("PATH: ", path)  
    print("EXISTS?: ", path.exists())
    if (path.exists()):
        print(path.read_text(encoding="utf-8")[:200]) 



        

            
#Main Method For Testing purposes 
def main():
    web = webLink()
    web.createServer()
    




if __name__ == '__main__':
    main()

