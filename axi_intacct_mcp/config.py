import os

from dotenv import load_dotenv

load_dotenv()

SAGE_COMPANY_ID = os.getenv("SAGE_COMPANY_ID")
SAGE_USER_ID = os.getenv("SAGE_USER_ID")
SAGE_USER_PASSWORD = os.getenv("SAGE_USER_PASSWORD")
SAGE_SENDER_ID = os.getenv("SAGE_SENDER_ID")
SAGE_SENDER_PASSWORD = os.getenv("SAGE_SENDER_PASSWORD")
SAGE_XML_URL = os.getenv("SAGE_XML_URL", "https://api.intacct.com/ia/xml/xmlgw.phtml")


def missing_credentials() -> list[str]:
    return [
        name
        for name, value in [
            ("SAGE_COMPANY_ID", SAGE_COMPANY_ID),
            ("SAGE_USER_ID", SAGE_USER_ID),
            ("SAGE_USER_PASSWORD", SAGE_USER_PASSWORD),
            ("SAGE_SENDER_ID", SAGE_SENDER_ID),
            ("SAGE_SENDER_PASSWORD", SAGE_SENDER_PASSWORD),
        ]
        if not value
    ]
