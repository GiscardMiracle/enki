"""Integrations page: GitHub App status and the values needed to set it up."""
import asyncio

from fastapi import APIRouter, Depends

from .. import auth, config, github, mailer
from ..auth import Viewer

router = APIRouter(prefix="/api/integrations", tags=["integrations"])

# What the GitHub App must be allowed to do (shown on the setup guide).
APP_PERMISSIONS = {
    "repository": {
        "Administration": "Read and write — create and delete repositories, manage collaborators and their access",
        "Contents": "Read and write — generate from template repositories, push exam submissions",
        "Metadata": "Read-only — mandatory",
    },
    "organization": {
        "Members": "Read and write — create the secret team of each assignment and manage its members",
        "Administration": "Read-only (optional) — lets ENKI check the base permission and repository creation settings",
    },
}


@router.get("/github")
async def github_status(v: Viewer = Depends(auth.require("integrations.manage"))):
    out = {
        "org": config.GITHUB_ORG,
        "prefix": config.REPO_PREFIX,
        "app_configured": github.configured(),
        "oauth_configured": github.oauth_configured(),
        "mail_configured": mailer.enabled(),
        "callback_url": f"{config.BASE_URL}/api/auth/github/callback",
        "homepage_url": config.BASE_URL,
        "permissions": APP_PERMISSIONS,
        "status": None,
        "error": None,
    }
    if github.configured():
        try:
            out["status"] = await asyncio.to_thread(lambda: github.client().status())
        except github.GitHubError as e:
            out["error"] = str(e)
    return out
