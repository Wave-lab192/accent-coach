import azure


def word(text, score, error="None", sounds=()):
    return {"Word": text, "AccuracyScore": score, "ErrorType": error,
            "Phonemes": [{"Phoneme": p, "AccuracyScore": s, "NBestPhonemes": [{"Phoneme": h}]} for p, s, h in sounds]}


def reply(*words):
    return {"RecognitionStatus": "Success", "NBest": [{"Words": list(words)}]}


good = azure.parse(reply(word("I", 98), word("love", 95, sounds=[("l", 90, "l")])))
assert good["passed"], good
r = azure.parse(reply(word("I", 98), word("love", 70, sounds=[("l", 30, "w"), ("v", 90, "v")])))
assert not r["passed"] and r["words"][1]["status"] == "wrong" and "love" in r["tip"], r
r = azure.parse(reply(word("I", 98), word("really", 0, "Omission")))
assert not r["passed"] and "skipped" in r["tip"], r
r = azure.parse(reply(word("I", 98), word("um", 90, "Insertion")))
assert not r["passed"] and "added" in r["tip"], r
# one bad sound is enough, even when the word average looks fine
assert not azure.parse(reply(word("think", 85, sounds=[("θ", 20, "t")])))["passed"]
assert not azure.parse({"RecognitionStatus": "NoMatch"})["passed"]
# SDK-style nesting is read too
assert azure.parse(reply({"Word": "hi", "PronunciationAssessment": {"AccuracyScore": 90, "ErrorType": "None"}}))["passed"]
print("ALL PASS")
