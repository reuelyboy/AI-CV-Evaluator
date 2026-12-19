#This class will be used to edit the database
#PROTOTYPE
#Store, Retrieve, Edit
from pathlib import Path

class dbHandler: 
    DB_FILE = str(Path(__file__).parent / "Database.txt")
    #Upon instantiation of dbHandler object, it will read in the data stored in Database.txt
    def __init__(self):
        self.dict = {}
        self.numRecords = 0
        self.ensureFile()
        with open(self.DB_FILE, "r") as f:
            for i, line in enumerate(f):
                if i < 2:
                    continue
                line = line.strip()
                if not line:
                    continue
                parts = line.split("$")
                if len(parts)!= 2:
                    print(f"Skipping malformed pdf: {i + 1}: {line!r}")
                    continue
                key, rawScore = parts[0].strip(), parts[1].strip()
                try:
                    score = self.cleanScore(rawScore)
                except ValueError:
                    print(f"Skipping wrong score on line: {i+1}: {line!r}")
                    continue
                self.dict[key] = score
                self.numRecords += 1
               
    
    #Simple method to return list of key:score pairs
    def getRecords(self):
        return self.dict
    #Removes enrty completely from both dictionary and textfile
    #NB Will change for actual implementation in final product to accomodate for MySQL
    def removeCV(self, key):
        key = str(key)
        if key in self.dict:
            del self.dict[key]
            self.numRecords -=1
            self.rewrite()
        else:
            print("record not found")

    #For prototype, rewrites entire database from there
    #Helper method for editing database
    def rewrite(self):
        with open(self.DB_FILE, "w") as f:
                f.write("ID#---Score\n")
                f.write("<_________>\n")
                for key, score in self.dict.items():
                    f.write(f"{key}${score}\n")

    #used to update score in both dict and text file
    def updateScore(self, key, nScore):
        key = str(key)
        if key not in self.dict:
            print("record not found")
            return
        try:
            self.dict[key] = self.cleanScore(nScore)
        except ValueError:
            print(f"ignoring non numeric score: {nScore!r}")
            return
        self.rewrite()

    #Used for helping find a untaken ID
    def findHighestID(self):
        ids = []
        for k in self.dict:
            try:
                ids.append(int(k))
            except ValueError:
                continue
        return max(ids) if ids else 0
    #Self-explanatory, adds an entry to the txt file
    def addCV(self, id:int, score:float):
        key = str(id)
        try:
            score = self.cleanScore(score)
        except ValueError:
            print(f"We cannot store non numeric score for ID")
            return
        if key in self.dict:
            self.dict[key] = score
            self.rewrite()
            return
        
        self.dict[key] = score
        self.numRecords += 1
        with open(self.DB_FILE, "a") as f:
            f.write(f"{key}${score}\n")


    #Helpers for validation
    def ensureFile(self):
        p = Path(self.DB_FILE)
        if not p.exists():
            with open(self.DB_FILE, "w") as f:
                f.write("ID#---Score\n")
                f.write("<_________>\n")
    @staticmethod
    def cleanScore(value):
        score = float(value)
        #Checking if the representation of the calculation for the score is a numeric answer
        if score != score:
            raise ValueError("Score is NaN")
        return max(0.0, min(10.0, score))

        

#Used for testing    
def main():
    temp = dbHandler()
    # print(temp.getRecords())
    # temp.updateScore("3", "2")
    # print(temp.getRecords())
    # temp.removeCV("2")
    # print(temp.getRecords())
    
    temp.addCV(11, 9.0)
    print(temp.getRecords())


if __name__ == '__main__':
    main()

