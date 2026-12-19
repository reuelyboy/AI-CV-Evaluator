#This class will be used to store info about individual CVs 
#Nothing crazy for prototype, but should help with other implemntations 
# from dbHandler import dbHandler
from dbHandler import dbHandler
class CV: 

    #Constructor takes in:
    # filePath of pdf 
    # score 
    # joblisting 
    # ID
    
    
    def __init__(self, filePath:str,  jobListing="General", score=0, ID=None):
        self.filePath = filePath
        self.jobPath = None
        self.jobListing = jobListing
        self.score = score
        self.ID = ID

    #getters
    def getID(self):
        return self.ID
    def getfilePath(self):
        return self.filePath
    def getJobListing(self):
        return self.jobListing
    def getScore(self):
        return self.score
    #setters 
    def setJobListing(self, nJob:str):
        self.jobListing = nJob
    def setScore(self, nScore:float):
        self.score = nScore