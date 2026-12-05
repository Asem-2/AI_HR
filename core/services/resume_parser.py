import docx


class ResumeParser:

    @staticmethod
    def extract_text(file_filed) -> str:

        name = (getattr(file_filed, "name", "") or "").lower()

        try:
            if name.endswith(".pdf"):
                return ResumeParser._extract_pdf(file_filed)
            if name.endswith(".docx"):
                return ResumeParser._extract_docx(file_filed)
            file_filed.open("rb")
            data = file_filed.read()
            file_filed.close()
            return data.decode("utf-8" , errors="ignore")
        except Exception as exc:
            raise ValueError(f"Could not read resume file: {exc}") from exc

    @staticmethod
    def _extract_pdf(file_filed) -> str:
        import pdfplumber
        text_parts=[]
        file_filed.open("rb")
        with pdfplumber.open(file_filed) as pdf:
            for page in pdf.pages:
                text_parts.append(page.extract_text() or "")
        file_filed.close()
        return "\n".join(text_parts).strip()

    @staticmethod
    def _extract_docx(file_filed) -> str:
        import docx
        file_filed.open("rb")
        document = docx.Document(file_filed)
        file_filed.close()
        return "\n".join(paragraph.text for paragraph in document.paragraphs).strip()