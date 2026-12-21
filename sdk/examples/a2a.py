"""Read the public Agent Card. Never treat an ordinary completed task as consent."""
import httpx
from skelo_adp import advertises, PROFILE

if __name__ == "__main__":
    r = httpx.get("https://iamskelo.com/.well-known/agent-card.json",
                  trust_env=False, follow_redirects=False, timeout=12)
    r.raise_for_status()
    card = r.json()
    if not advertises(card) or not any(
        x.get("protocolVersion") == "1.0" and x.get("protocolBinding") == "HTTP+JSON"
        and x.get("url") == "https://iamskelo.com/adp"
        for x in card.get("supportedInterfaces", [])
    ):
        raise SystemExit("No compatible interface")
    print(PROFILE, "advertised. Enrollment and consent still required.")
