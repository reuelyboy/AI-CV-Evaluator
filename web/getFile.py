from http.server import SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import sys, re, os, hashlib, threading
from pathlib import Path
from CV_class import CV
import json


#SafeGuard 
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cvpipe.extract import IngestError
#Used when the input size is too large 
class UploadTooLarge(Exception):
    pass

class getFile(SimpleHTTPRequestHandler):
    evaluator = None
    UPLOAD_DIR = "Storage"
    MAX_BODY = 60 * 1024 * 1024
    MAX_CVS = 25

    @staticmethod
    def isPDF(data):
        return bool(data) and data.startswith(b"%PDF")

    #Multipart parsing 
    def readForm(self):
        contentType = self.headers.get("Content-Type", "")
        #Safety Net 
        if "boundary=" not in contentType:
            return {}
        
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return {}
        
        if length <=0 :
            return{}
        if length > self.MAX_BODY:
            raise UploadTooLarge(f"Upload is too large(max {self.MAX_BODY // (1024*1024)}MB)")
        

        boundary = contentType.split("boundary=",1)[1].strip().strip('"').encode()
        delim = b"--" + boundary
        body = self.rfile.read(length)
        files = {}
        for block in body.split(delim):
            if not block or block.startswith(b"--"):
                continue
            #The \r\n is used for framing by the formData object 
            if block.startswith(b"\r\n"):
                block = block[2:]
            if block.endswith(b"\r\n"):
                block = block[:-2]
            
            #Separates header block from files bytes and splits the first occurance 
            headSect, _, content = block.partition(b"\r\n\r\n")
            headers = headSect.decode("utf-8", "replace")
            name = re.search(r'name="([^"]*)"', headers )
            fName = re.search(r'filename="([^"]*)"', headers)

            if name and fName:
                files.setdefault(name.group(1), []).append((fName.group(1), content))
        return files
    
    #Helper, saves filneame into TestCases, for now
    def save(self, part):
        name, data = part
        os.makedirs(self.UPLOAD_DIR, exist_ok=True)

        #Strip any path components; fall back if name is empty 
        safe = os.path.basename(name).replace("\\", "_").strip()
        if not safe:
            safe = "upload.pdf"
        hash = hashlib.sha256(data).hexdigest()[:8]
        path = os.path.join(self.UPLOAD_DIR, f"{hash}_{safe}")

        with open(path, "wb") as f:
            f.write(data)
        print(f"SAVED {os.path.abspath(path)} ({len(data)} Bytes)")
        return path
    
    #Server Replies
    def reply(self, code, text):
        #Communicates to the browser that the function is done 
        self.send_response(code)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        #Communicates the score to the browser
        self.wfile.write(str(text).encode())

    #Used to convert CVs into cv objects
    def toCV(self, part, jobPath=None):
        fName, data = part
        if not self.isPDF(data):
            print("Skipping Non-PDF")
            return None
        cv = CV(filePath=self.save(part))
        cv.jobPath = jobPath
        return cv
    
    #Helper, Turns form parts into Cv objects, simplifies handlers for paths 
    def buildCVs(self, files):
        jobPath = None
        if "job" in files:
            jobName, jobData = files["job"][0]
            if self.isPDF(jobData):
                jobPath = self.save(files["job"][0])
            else:
                print("Skipping over the non PDF job")
        cvs = []
        for part in files.get("cv", [])[:self.MAX_CVS]:
            cv = self.toCV(part, jobPath)
            if cv is not None:
                cvs.append(cv)
        return cvs
    
    #Evaluation handler - This is only for the personal use(One cv)
    def handleEvaluate(self, files):
        cvs = self.buildCVs(files)
        if not cvs:
            return self.reply(400, json.dumps({"error": "No valid CV received"}))
        try:
            cv = self.evaluator.evaluate(cvs[0])
        except (ValueError, IngestError) as e:
            return self.reply(400, json.dumps({"error": str(e)}))
        result = {"name": os.path.basename(cv.filePath), "score": cv.getScore(), "annotated": getattr(cv, "annotatedPath", None), "warnings": getattr(cv, "warnings", []),
                  "confidence": getattr(cv, "confidence", None), "dispersion": getattr(cv,"dispersion", None), "criterionDispersion": getattr(cv, "criterionDispersion", {}), 
                  "canRewrite": getattr(cv, "canRewrite", False)}
        self.reply(200, json.dumps(result))

    #Handles rewriting - Also only personal use
    def handleRewrite(self, files):
        cvs = self.buildCVs(files)
        if not cvs:
            return self.reply(404, "No valid CV received")
        cv = cvs[0]
        try:
            improved = self.evaluator.rewrite(cv)
            self.reply(200, json.dumps({"rewrite": improved}))
        except Exception as e: 
            print("Rewrite failed: " + str(e))
            self.reply(500, json.dumps({"error": str(e)}))
    
    #Handles Ranking and batch processing - only used for organisational use 
    def handleRank(self, files):
        cvs = self.buildCVs(files)
        if not cvs:
            return self.reply(400, "No valid CV received")
        ranked = self.evaluator.rank(cvs)
        ranking = [{"rank": i, "name": os.path.basename(c.filePath), "score": c.getScore(), "annotated": getattr(c, "annotatedPath", None), 
                    "warnings": getattr(c, "warnings", None), "confidence": getattr(c, "confidence", None)}
                   for i, c in enumerate(ranked, start=1)]
        self.reply(200, json.dumps(ranking))

    def handleExit(self):
        self.reply(200, json.dumps({"status": "Server Shutting down"}))
        #The exit has to work in a separate thread to make sure that always terminates the program when called(avoids deadlocks)
        threading.Thread(target=self.server.shutdown, daemon=True).start()
    
    #This methood answers the browsers prefligh, allowing it to send the file 
    #The strings are atandardised and have to be that exactly for the browser to understand
    def do_OPTIONS(self):
        #This status code represents "OK"
        self.send_response(204)
        #These are CORS permission headers, and they get attached to teh reply
        #THey tell teh browser that any website can call it, and the POST and OPTIONS methods 
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        #Just signals that the above are the headers that are being used 
        self.end_headers()

    

    #Upload and evaluate
    def do_POST(self):
        try:
            files = self.readForm()
            #Checking paths to see what kind of operation needs to be carried out 
            if self.path == "/evaluate":
                self.handleEvaluate(files)
            #Only used for organisational use
            elif self.path == "/rank":
                self.handleRank(files)
            #Only used for personal use
            elif self.path == "/rewrite":
                self.handleRewrite(files)
            elif self.path == "/exit":
                self.handleExit()
            else:
                self.reply(404, "Unknown Endpoint")
        except UploadTooLarge as e:
            self.reply(413, json.dumps({"error": str(e)}))
        except Exception as e: 
            print("REQUEST FAILED: " + str(e))
            self.reply(500, json.dumps({"error": str(e)}))
 
 