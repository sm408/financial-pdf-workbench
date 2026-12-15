"""Exceptions raised by the PDF tools."""

PAPER = {"A3": (842, 1191), "A4": (595, 842), "A5": (420, 595), "LETTER": (612, 792), "LEGAL": (612, 1008), "TABLOID": (792, 1224)}


class PdfToolsError(Exception):
    """Base class for PDF tool errors."""
    pass


class PasswordRequired(PdfToolsError):
    """The PDF is encrypted and no password was given."""
    pass


class WrongPassword(PdfToolsError):
    """The given password does not open the PDF."""
    pass
