from transformers import pipeline 

print("Loading Model...")
classifier = pipeline("zero-shot-classification", model="facebook/bart-large-mnli")
LABELS = ["Chef", "junior software engineer", "data scientist", "not a software role"]
TEST_CASES = [{"cv" : "10 years leading culinary teams. Expert in Oniona, Tomatoes, and Gordon Ramsey.", "expected": "Chef",}
              ,{"cv": "Recent CS graduate. Built two small web apps in a bootcamp.", "expected": "junior software engineer",}
              ,{"cv": "PhD in statistics. Builds ML models daily in pandas and scikit-learn.", "expected": "data scientist",}
              ,{"cv": "15 years as a head chef running a fine-dining kitchen", "expected": "not a software role"}]


def predict(cv_text): 
    raw = classifier(cv_text, LABELS)
    return{"prediction": raw["labels"][0],
           "confidence": raw["scores"][0]}

def run_harness(cases):
    correct = 0
    for i, case in enumerate(cases, start=1):
        result = predict(case["cv"])
        is_right = (result["prediction"] == case["expected"])
        correct += is_right

        mark = "PASS" if is_right else "FAIL"
        print(f"Case {i}: [{mark}]")
        print(f"    expected : {case['expected']}")
        print(f"    predicted: {result['prediction']}   ({result['confidence']:.0%})")

    accuracy = correct / len(cases)
    print(f"\nRESULT: {correct}/{len(cases)} correct = {accuracy:.0%} accuracy")


run_harness(TEST_CASES)