"""Carrega `.env` e `.env.local` em desenvolvimento (Neon CLI grava em `.env.local`)."""

from pathlib import Path


def load_local_env() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return

    base = Path(__file__).resolve().parent.parent
    load_dotenv(base / ".env")
    load_dotenv(base / ".env.local", override=True)