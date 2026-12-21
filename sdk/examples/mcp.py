"""Read-only live MCP discovery, no credentials or tool mutations."""
from skelo_adp import discover

if __name__ == "__main__":
    caps = discover()
    if "adp_create_deal" not in caps["mcpTools"]:
        raise SystemExit("Signed profile not available")
    print("Compatible tools", *caps["mcpTools"], sep="\n")
    print("Access granted by discovery:", caps["authorized"])
