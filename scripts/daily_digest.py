"""Récapitulatif quotidien des échéances par e-mail, envoyé depuis le serveur interne.

Les données ne quittent pas le serveur (règle n° 4) : le script lit la base locale et envoie par le
serveur SMTP de l'organisation. Il se lance par cron (ou par le service « digest » de docker compose).

Usage :
    python scripts/daily_digest.py --dry-run          # affiche le récapitulatif sans l'envoyer
    python scripts/daily_digest.py                    # envoie aux utilisateurs abonnés
    python scripts/daily_digest.py --daily-at 07:30   # boucle : un envoi par jour à l'heure indiquée

Variables d'environnement :
    FISCALIS_SMTP_HOST, FISCALIS_SMTP_PORT (587), FISCALIS_SMTP_USER, FISCALIS_SMTP_PASSWORD,
    FISCALIS_SMTP_STARTTLS (1), FISCALIS_DIGEST_FROM, FISCALIS_DIGEST_TO (destinataires supplémentaires),
    FISCALIS_DIGEST_SKIP_EMPTY (1 : pas d'envoi si rien à signaler), FISCALIS_DATABASE_URL.
"""

from __future__ import annotations

import argparse
import os
import smtplib
import sys
import time
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.digest import Digest, DigestItem, build_digest, render_html, render_text
from db import analysis, users
from db import services as svc
from db.session import make_engine, make_session_factory, session_scope, upgrade_schema

PARIS = ZoneInfo("Europe/Paris")
KIND_LABELS = {"limite": "Délai à respecter", "ouverture": "Ouverture", "vigilance": "Délai de l'administration",
               "information": "Rappel"}


def collect(session, today: date) -> tuple[Digest, list[str]]:
    settings = svc.get_settings(session)
    items = [DigestItem(d.case.reference, d.label, d.display_date, d.legal_date, KIND_LABELS.get(d.kind, d.kind),
                        d.to_confirm)
             for d in svc.active_deadlines(session) if not d.done and d.display_date is not None
             and d.kind in ("limite", "ouverture")]
    pending = [f"{n.case.reference} · {n.title} — date de réception à confirmer"
               for n in svc.pending_confirmations(session)]
    pending += [f"{n.case.reference} · {n.title} — courrier à analyser et valider"
                for n in analysis.pending_analyses(session)]
    digest = build_digest(items, today, reminder_days=settings.reminder_days, imminent_days=settings.imminent_days,
                          pending=pending)
    return digest, users.digest_recipients(session, os.environ.get("FISCALIS_DIGEST_TO"))


def build_message(digest: Digest, recipients: list[str], sender: str) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = digest.subject
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message.set_content(render_text(digest))
    message.add_alternative(render_html(digest), subtype="html")
    return message


def send(message: EmailMessage, env: dict[str, str] | None = None) -> None:
    env = dict(os.environ if env is None else env)
    host = env.get("FISCALIS_SMTP_HOST")
    if not host:
        raise SystemExit("FISCALIS_SMTP_HOST n'est pas défini : envoi impossible (utilisez --dry-run).")
    port = int(env.get("FISCALIS_SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=30) as smtp:
        if env.get("FISCALIS_SMTP_STARTTLS", "1") == "1":
            smtp.starttls()
        if env.get("FISCALIS_SMTP_USER"):
            smtp.login(env["FISCALIS_SMTP_USER"], env.get("FISCALIS_SMTP_PASSWORD", ""))
        smtp.send_message(message)


def run_once(*, dry_run: bool, today: date | None = None, factory=None) -> int:
    factory = factory or make_session_factory(make_engine())
    today = today or datetime.now(PARIS).date()
    with session_scope(factory) as session:
        digest, recipients = collect(session, today)
    if dry_run:
        print(render_text(digest))
        print(f"\nDestinataires : {', '.join(recipients) or 'aucun'}")
        return 0
    if digest.empty and os.environ.get("FISCALIS_DIGEST_SKIP_EMPTY", "1") == "1":
        print("Rien à signaler : aucun envoi.")
        return 0
    if not recipients:
        print("Aucun destinataire (utilisateurs abonnés ou FISCALIS_DIGEST_TO).")
        return 1
    sender = os.environ.get("FISCALIS_DIGEST_FROM", "fiscalis@localhost")
    send(build_message(digest, recipients, sender))
    print(f"Récapitulatif envoyé à {len(recipients)} destinataire(s).")
    return 0


def seconds_until(hour_minute: str, now: datetime) -> float:
    hour, minute = (int(x) for x in hour_minute.split(":"))
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="affiche le récapitulatif sans l'envoyer")
    parser.add_argument("--daily-at", metavar="HH:MM", help="boucle : un envoi par jour à l'heure de Paris indiquée")
    args = parser.parse_args()
    upgrade_schema()
    if not args.daily_at:
        return run_once(dry_run=args.dry_run)
    while True:  # pragma: no cover - boucle de service
        time.sleep(seconds_until(args.daily_at, datetime.now(PARIS)))
        try:
            run_once(dry_run=args.dry_run)
        except Exception as exc:  # une erreur d'envoi ne doit pas arrêter le service
            print(f"Échec du récapitulatif : {exc}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
