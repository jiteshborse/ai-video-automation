# Launch AI Shorts Studio local automation dashboard at http://127.0.0.1:8765
Start-Process "http://127.0.0.1:8765"
& "D:\AI-Shorts-Studio\.venv\Scripts\python.exe" -m studio.cli dashboard --host 127.0.0.1 --port 8765
