"""Жүйені іске қосу: python run.py  →  http://127.0.0.1:5000"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    print("AgroCycle іске қосылды:  http://127.0.0.1:5000   (dastarkhan / rest123, bereke / farm123)")
    app.run(host="127.0.0.1", port=5000, debug=False)
