import sys
from pathlib import Path

# Add the backend/rag directory to Python's module search path
RAG_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAG_DIR))

from app.ingest import language_of

samples = {
    "English": "Flood risk assessment is important for disaster management and emergency planning.",
    "Hindi": "बाढ़ से प्रभावित क्षेत्रों में लोगों को सुरक्षित स्थानों पर जाना चाहिए। प्रशासन को तुरंत सहायता प्रदान करनी चाहिए।",
    "Marathi": "पूरग्रस्त भागातील नागरिकांनी सुरक्षित ठिकाणी स्थलांतर करावे. प्रशासनाने तातडीने मदतकार्य सुरू करावे."
}

for name, text in samples.items():
    print(f"{name}: {language_of(text)}")