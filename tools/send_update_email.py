"""Send one product update to an eligible Firebase UID. Defaults to a dry run."""
import argparse
from email.message import EmailMessage
from email.utils import parseaddr
import os
from pathlib import Path
import smtplib
import ssl
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from firebase_admin import auth
from app.media_api.firebase_gateway import FirebaseGateway


def recipient(gateway, uid):
    user = auth.get_user(uid, app=gateway.app)
    if user.disabled or not user.email_verified or not user.email:
        return None
    binding = gateway.db.collection('accountBindings').document(uid).get(timeout=10, retry=None)
    if not binding.exists or binding.to_dict().get('status') != 'ACTIVE':
        return None
    subscription = gateway.db.collection('updateSubscriptions').document(uid).get(timeout=10, retry=None)
    if not subscription.exists:
        return None
    saved = subscription.to_dict()
    return user.email if saved.get('active') is True and saved.get('email') == user.email else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', default='duolink-jun')
    parser.add_argument('--key', type=Path, required=True)
    parser.add_argument('--uid', required=True)
    parser.add_argument('--subject', required=True)
    parser.add_argument('--body-file', type=Path, required=True)
    parser.add_argument('--send', action='store_true')
    args = parser.parse_args()
    if not args.uid or '/' in args.uid or '\\' in args.uid or len(args.uid) > 128:
        parser.error('Use a valid Firebase UID')
    gateway = None
    try:
        body = args.body_file.read_text(encoding='utf-8').strip()
        if not body or len(body) > 10000 or not args.subject.strip() or any(c in args.subject for c in '\r\n'):
            parser.error('Provide a nonempty subject and an update of at most 10,000 characters')
        gateway = FirebaseGateway(args.project, None, key_path=args.key)
        if not args.send:
            print('Eligible recipient: yes' if recipient(gateway, args.uid) else 'Eligible recipient: no')
            return 0
        origin = os.environ['DUOLINK_UPDATES_ORIGIN'].rstrip('/')
        url = urlsplit(origin)
        sender = os.environ['DUOLINK_UPDATES_FROM']
        if url.scheme != 'https' or not url.hostname or url.username or url.password or url.path or url.query or url.fragment:
            parser.error('Set DUOLINK_UPDATES_ORIGIN to the HTTPS service origin')
        if parseaddr(sender)[1] != sender or '@' not in sender or any(c in sender for c in '\r\n'):
            parser.error('Set DUOLINK_UPDATES_FROM to a sender email address')
        with smtplib.SMTP_SSL(os.environ['DUOLINK_SMTP_HOST'], int(os.getenv('DUOLINK_SMTP_PORT', '465')),
                             context=ssl.create_default_context(), timeout=15) as smtp:
            smtp.login(os.environ['DUOLINK_SMTP_USER'], os.environ['DUOLINK_SMTP_PASSWORD'])
            target = recipient(gateway, args.uid)
            if not target:
                print('Skipped: no active consent for this verified email.')
                return 0
            message = EmailMessage()
            message['Subject'] = '[DUOLINK] ' + args.subject
            message['From'], message['To'] = sender, target
            message.set_content(f'{body}\n\nDUOLINK 업데이트 소식\n수신 해지: {origin}/account\n문의: {sender}\n')
            smtp.send_message(message)
            print('Submitted to mail server.')
        return 0
    except Exception as error:
        print(f'Update email failed ({type(error).__name__}).', file=sys.stderr)
        return 1
    finally:
        if gateway:
            gateway.close()


if __name__ == '__main__':
    raise SystemExit(main())
