import asyncio
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings


def _send(recipient: str, subject: str, message: str):
    email = EmailMessage()
    email["From"] = settings.smtp_from
    email["To"] = recipient
    email["Subject"] = subject
    email.set_content(message)
    context = ssl.create_default_context()
    if settings.smtp_security == "ssl":
        client = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=10, context=context
        )
    else:
        client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10)
    with client:
        if settings.smtp_security == "starttls":
            client.starttls(context=context)
        client.login(settings.smtp_username, settings.smtp_password)
        client.send_message(email)


async def send_email(recipient: str, subject: str, message: str):
    await asyncio.to_thread(_send, recipient, subject, message)
