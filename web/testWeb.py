#Claude assistance
#Creating unit tests for readfrom 
import io 
import sys 
from pathlib import Path
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"web"))

from getFile import getFile
#Builds a multipart formData body name, filename, and content parts. Works in bytes 
def build_multipart(boundary: str, parts: list[tuple[str, str, bytes]]) -> bytes: 
    out = b""
    for name, filename, content, in parts: 
        out+= b"--" + boundary.encode() + b"\r\n"
        out+= f'content-disposition: form data; name="{name}"; filename="{filename}"\r\n'.encode()
        out+= b"content type: application/octet stream\r\n\r\n"
        out+= content + b"\r\n"
    return out 
#builds a getfFIle handler without creating a server And then hand it the headers and input stream
def makeHandler(contentType: str, body: bytes) -> getFile:
    h = getFile.__new__(getFile)
    h.headers = {"Content-Type": contentType, "Content-Length": str(len(body))}
    h.rfile = io.BytesIO(body)
    return h 

#Tests
#Tests if the right files that were stored are returned when called upon 
def test_readForm_extarcts_cv_and_Job():
    body = build_multipart("----test", [("cv", "alex.pdf", b"PDFBYTES1"),("job", "sec.pdf", b"PDFBYTES2")])
    files = makeHandler("mulipart; boundary=----test", body).readForm()
    assert set(files) == {"cv", "job"}
    assert files["cv"] == [("alex.pdf", b"PDFBYTES1")]
    assert files["job"] == [("sec.pdf", b"PDFBYTES2")]

#Tests whether a non-multipart method breaks the method.
# Defended against this by inserting an empty dict if not multipart.  
def test_readForm_nonmultipart_returns_empty():
    files = makeHandler("application/pdf", b"not multipart at all").readForm()
    assert files == {}

#Just makes sure that if only a CV is uploaded, that a default or incorrect job listing is not applied 
def test_readForm_cv_only():
    body = build_multipart("----test", [("cv", "alex.pdf", b"PDFBYTES1")])
    files = makeHandler("multipart; boundary=----test", body).readForm()
    assert set(files) == {"cv"}
    assert "job" not in files 

#Ensures that the \r\n remain in the pdf file after transmission, as these are a necessity for pdfs 
def test_readfrom_preserves_binary_byets():
    payload = b"%PDF-1.4\r\nline2\r\nend"
    body = build_multipart("----test", [("cv", "x.pdf", payload)])
    files = makeHandler("multipart; boundary=----test", body).readForm()
    assert files["cv"][0][1] == payload

def testWarnings():
    from CV_class import CV
    cv = CV(filePath="Storage/abc12345_alex.pdf")
    cv.setScore(3.0)
    cv.warnings = ["3 invisible characters removed - possible hidden text or prompt injection"]
    cv.confidence = "low"
    cv.dispersion = 2.0
    cv.criterionDispersion = {"impact": 2.1}

    #Fake returns the prevuilt cv without using the council 
    class FakeEvaluator:
        def evaluate(self, c):
            return cv
    h = getFile.__new__(getFile)
    h.evaluator = FakeEvaluator()
    h.buildCVs = lambda files: [cv]
    captured = {}
    h.reply = lambda code, text: captured.update(code=code, body=json.loads(text))

    h.handleEvaluate({"cv": [("alex.pdf", b"%PDF")]})

    assert captured["code"] == 200
    assert captured["body"]["warnings"] == cv.warnings
    assert captured["body"]["confidence"] == "low"
    assert captured["body"]["dispersion"] == 2.0

#ingest error
def test_ingestError():
    from cvpipe.extract import IngestError
    class FakeEvaluator:
        def evaluate(self, c):
            raise IngestError("corrupt PDF: SystemShock.pdf")
        
    h = getFile.__new__(getFile)
    h.evaluator = FakeEvaluator()
    h.buildCVs = lambda files: ["dummy"]
    captured = {}
    h.reply = lambda code, text: captured.update(code=code, body=json.loads(text))

    h.handleEvaluate({"cv": [("SystemShock.pdf", b"%PDF")]})
    assert captured["code"] == 400
    assert "corrupt" in captured["body"]["error"].lower()
#Two different cvs with same name
def test_hash_keyed_upload_names(tmp_path):
    h = getFile.__new__(getFile)
    h.UPLOAD_DIR = str(tmp_path)

    p1 = h.save(("Alex Turner.pdf", b"%PDF-1.4 content ONE"))
    p2 = h.save(("Alex Turner.pdf", b"%PDF-1.4 content TWO"))

    assert p1 != p2
    assert Path(p1).exists() and Path(p2).exists()

    p3 = h.save(("Alex Turner.pdf", b"%PDF-1.4 content ONE"))
    assert p3 == p1
#Testing taht rank sorts high to low and skips cvs that cant be read 
def test_rank_sorts_andSkips():
    from webLink import webLink
    from CV_class import CV
    w = webLink.__new__(webLink)
    def fake_eval(cv):
        if "bad" in cv.filePath:
            raise ValueError("unreadable")
        cv.setScore(float(cv.filePath.split("_")[-1]))
        return cv
    w.evaluate = fake_eval

    cvs = [CV(filePath="a_3.0"), CV(filePath="b_bad"), CV(filePath="c_8.0")]
    ranked = w.rank(cvs)
    assert[c.filePath for c in ranked] == ["c_8.0", "a_3.0"]

#TEsting db_handler stores to disk and reads back in a temp file 
def test_dbhandler_read_write(tmp_path, monkeypatch):
    from dbHandler import dbHandler
    monkeypatch.setattr(dbHandler, "DB_FILE", str(tmp_path / "testdb.txt"))

    db = dbHandler()
    db.addCV(1, 7.5)
    db.addCV(2, 3.2)

    db2 = dbHandler()
    assert db2.getRecords()["1"] == 7.5
    assert db2.getRecords()["2"] == 3.2

    db2.updateScore("1", 9.0)
    assert dbHandler().getRecords()["1"] == 9.0

def test_evaluate_fake_council(monkeypatch):
    import webLink as wl 
    from CV_class import CV

    #Fake ingest doc with over 100 char flor
    class FakeDoc:
        doc_id = "deedbeefcafef00d"
        clean_text = "Experienced Engineer. " * 20
        warnings = []
        hidden_text = ""
    fakeDoc = FakeDoc()
    monkeypatch.setattr(wl, "ingest", lambda path, doc_kind: (fakeDoc, {}))

    #Forcing a miss
    puts = []
    monkeypatch.setattr(wl.cache, "cache_key", lambda **kw: "fakekey")
    monkeypatch.setattr(wl.cache, "get", lambda key, *a, **k: None)
    monkeypatch.setattr(wl.cache, "put", lambda key, v, *a, **k: puts.append(v))

    #Fake council with 2 members returns a non-abstaining methdo 
    class FakeVerdict:
        abstained = False
    class FakeMember:
        def __init__(self, mid):
            self.called = False
            self.config = type("C", (), {"member_id": mid, "member_version": "1", "weights": {}})()
            self.provider = type("P", (), {"identity": lambda self: {"model": "fake"}})()
        def score(self, doc, job):
            self.called = True
            return FakeVerdict()
    members = [FakeMember("ats_screener"), FakeMember("sceptic")]

    #fake aggregation to capture what the council handed it and return a fixed result 
    seen = {}
    class FakeCouncil:
        score_out_of_10 = 3.5
        confidence = "medium"
        dispersion = 1.2
        criterion_dispersion = {"impact": 1.0}

    def fakeAggregate(docID, verdicts, weights, jobID):
        seen["verdicts"] = verdicts
        seen["docID"] = docID
        return FakeCouncil()
    monkeypatch.setattr(wl, "aggregate", fakeAggregate)

    #Neutralising PDF annotation so nothing can touch the disk 
    monkeypatch.setattr(wl, "annotate_pdf", lambda *a, **k: None)

    #FakeDB so nonReal prototype file is read
    class FakeDB: 
        def __init__(self):
            self.added = []
        def findHighestID(self):
            return 4
        def addCV(self, id, score):
            self.added.append((id, score))
    
    #Build a wbelink without __init__
    w= wl.webLink.__new__(wl.webLink)
    w.members = members
    w.weights = {"ats_screener": {}, "sceptic": {}}
    w.db = FakeDB()

    cv = CV(filePath="Storage/alex.pdf")
    result = w.evaluate(cv)

    #loop over council members and score for each 
    assert all(m.called for m in members)

    #Aggregate the verdicts 
    assert seen["docID"] == fakeDoc.doc_id
    assert len(seen["verdicts"]) == 2

    #Cache miss, so run member, get cache result, member.score() ran both fresh verdicst cached 
    assert len(puts) == 2

    #Apply result to CV, score, confidence and dispersion copied off council onto CV
    assert result.score == 3.5
    assert result.confidence == "medium"
    assert result.dispersion == 1.2
    assert result.criterionDispersion == {"impact": 1.0}

    #compute cnRewrite, score 3.5 (<5), readbale, no CJK is a flagged rewritable
    assert result.canRewrite is True

    #assign ID and save it to DB
    assert result.ID == 5
    assert w.db.added == [(5, 3.5)]

