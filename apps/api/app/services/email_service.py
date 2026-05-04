import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from app.config import settings
import logging
logger = logging.getLogger(__name__)


def _get_otp_html(otp: str, action: str) -> str:
    return f"""
    <div style="font-family: Arial, sans-serif; max-width: 480px; margin: 0 auto; background: #0f0f13; color: #ffffff; border-radius: 12px; overflow: hidden;">
      <div style="background: linear-gradient(135deg, #7c3aed, #4f46e5); padding: 32px; text-align: center;">
        <h1 style="margin: 0; font-size: 28px; font-weight: 800; letter-spacing: -1px;">TournaX</h1>
        <p style="margin: 6px 0 0; opacity: 0.85; font-size: 13px;">Compete. Win. Dominate.</p>
      </div>
      <div style="padding: 32px;">
        <h2 style="margin: 0 0 8px; font-size: 20px;">Your Verification Code</h2>
        <p style="color: #a0a0b0; font-size: 14px; margin: 0 0 24px;">Use the code below to {action}. It expires in <strong style="color:#fff">10 minutes</strong>.</p>
        <div style="background: #1e1e2e; border: 2px solid #7c3aed; border-radius: 10px; padding: 24px; text-align: center; margin-bottom: 24px;">
          <span style="font-size: 40px; font-weight: 900; letter-spacing: 12px; color: #a78bfa;">{otp}</span>
        </div>
        <p style="color: #a0a0b0; font-size: 12px; margin: 0;">If you didn't request this, you can safely ignore this email.</p>
      </div>
    </div>
    """


async def send_otp_email(to: str, otp: str, purpose: str) -> None:
    if not settings.GMAIL_USER or not settings.GMAIL_APP_PASSWORD:
        raise Exception("GMAIL_USER and GMAIL_APP_PASSWORD environment variables must be set")

    subject = "TournaX - Verify Your Email" if purpose == "register" else "TournaX - Reset Your Password"
    action = "complete your registration" if purpose == "register" else "reset your password"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"TournaX <{settings.GMAIL_USER}>"
    msg["To"] = to

    html_part = MIMEText(_get_otp_html(otp, action), "html")
    msg.attach(html_part)

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(settings.GMAIL_USER, settings.GMAIL_APP_PASSWORD)
        server.sendmail(settings.GMAIL_USER, to, msg.as_string())
