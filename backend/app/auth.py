"""Who is calling? Supabase issues a login token; we ask Supabase if it is valid.

Asking Supabase (instead of checking the token's signature ourselves) costs one
network call per request, but works with every key type Supabase uses and
notices logouts immediately.
"""
import os

import httpx
from fastapi import Header, HTTPException


def get_user_id(authorization: str = Header(default="")) -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Please log in")
    try:
        response = httpx.get(
            f"{os.environ['SUPABASE_URL']}/auth/v1/user",
            headers={"Authorization": f"Bearer {token}", "apikey": os.environ["SUPABASE_ANON_KEY"]},
            timeout=10,
        )
    except httpx.HTTPError:
        raise HTTPException(503, "Could not reach the login service")
    if response.status_code != 200:
        raise HTTPException(401, "Your session has expired. Please log in again.")
    return response.json()["id"]
