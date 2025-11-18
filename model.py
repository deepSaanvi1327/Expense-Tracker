import joblib

model = joblib.load("model.pkl")
vectorizer = joblib.load("vectorizer.pkl")

def predict_category(description):
    X = vectorizer.transform([description])
    return model.predict(X)[0]

