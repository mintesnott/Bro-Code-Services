import getpass
import sys
import uuid

import httpx

BASE = "http://127.0.0.1:8000/api/v1"


def check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    return ok


def main() -> None:
    email = input("Admin email: ").strip()
    password = getpass.getpass("Password: ")
    results: list[bool] = []

    with httpx.Client(base_url=BASE, timeout=10) as c:
        r = c.post("/auth/login", data={"username": email, "password": password})
        ok = r.status_code == 200 and "access_token" in r.json()
        results.append(check("1. Admin login", ok, f"(HTTP {r.status_code})"))
        if not ok:
            sys.exit(1)
        auth = {"Authorization": f"Bearer {r.json()['access_token']}"}

        r = c.get("/auth/me", headers=auth)
        results.append(check("1b. /auth/me returns admin", r.status_code == 200 and r.json().get("email") == email.lower()))

        r = c.get("/catalog/categories")
        results.append(check("2. Public category listing", r.status_code == 200 and len(r.json()) > 0, f"({len(r.json())} categories)"))

        r = c.get("/catalog/categories/ethio-telecom-limited-daily")
        products = r.json().get("products", []) if r.status_code == 200 else []
        results.append(check("3. Public product listing", len(products) >= 2, f"({len(products)} products)"))
        if products:
            r = c.get(f"/catalog/products/{products[0]['id']}")
            results.append(check("3b. Single product", r.status_code == 200))

        results.append(check("5. Admin endpoint, no token -> 401", c.get("/admin/categories").status_code == 401))
        r = c.get("/admin/categories", headers={"Authorization": "Bearer garbage"})
        results.append(check("5b. Admin endpoint, bad token -> 401", r.status_code == 401))

        name = f"Smoke {uuid.uuid4().hex[:6]}"
        r = c.post("/admin/categories", json={"name": name}, headers=auth)
        created = r.status_code == 201
        results.append(check("4. Create category", created, f"(HTTP {r.status_code})"))
        if created:
            r = c.delete(f"/admin/categories/{r.json()['id']}", headers=auth)
            results.append(check("4b. Delete empty category", r.status_code == 204, f"(HTTP {r.status_code})"))

    print(f"\n{sum(results)}/{len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()