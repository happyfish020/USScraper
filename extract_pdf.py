"""Extract text from PDF for analysis."""
import sys

try:
    import PyPDF2
    with open('USRiskDetect_Design.pdf', 'rb') as f:
        reader = PyPDF2.PdfReader(f)
        text = '\n'.join([page.extract_text() for page in reader.pages[:10]])
        print(text)
except ImportError:
    print("PyPDF2 not installed. Trying pypdf...")
    try:
        import pypdf
        with open('USRiskDetect_Design.pdf', 'rb') as f:
            reader = pypdf.PdfReader(f)
            text = '\n'.join([page.extract_text() for page in reader.pages[:10]])
            print(text)
    except ImportError:
        print("No PDF library found. Please install: pip install PyPDF2 or pypdf")
        sys.exit(1)
