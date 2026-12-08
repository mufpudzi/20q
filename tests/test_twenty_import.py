from app.services.twenty_import import import_candidates


class FakeProvider:
    base_url = "http://twenty.local"
    def get(self, path, params=None):
        company = {
            "id": "company-uuid", "name": "Acme Financial", "industry": "FINANCIAL_SERVICES",
            "numberOfEmployees": 1200, "domainName": {"primaryLinkUrl": "acme.example"},
            "employeesSourceUrl": {"primaryLinkUrl": "https://acme.example/annual-report"},
            "linkedinLink": {"primaryLinkUrl": "https://www.linkedin.com/company/acme"},
            "address": {"addressCountry": "United States", "addressCity": "New York"},
        }
        person = {
            "id": "person-uuid", "jobTitle": "Director of Software Engineering",
            "name": {"firstName": "Ada", "lastName": "Leader"},
            "emails": {"primaryEmail": "ada@acme.example"}, "phones": {},
            "linkedinLink": {"primaryLinkUrl": "https://example.com/ada"}, "emailOptOut": False,
        }
        if path == "/rest/companies" and (params or {}).get("depth") == 0:
            return {"data": {"companies": [company]}, "pageInfo": {"hasNextPage": False}}
        if path == "/rest/people":
            return {"data": {"people": [person]}}
        raise AssertionError((path, params))


def test_twenty_import_preserves_tenure_gap(db):
    report = import_candidates(db, FakeProvider(), company_limit=1)
    assert report["companies"] == 1 and report["contacts"] == 1
    assert report["eligible_contacts"] == 0 and report["twenty_writes"] == 0
    contact = db.fetch_one("SELECT * FROM contacts")
    assert contact["role_start_date"] == "" and contact["role_source_url"] == ""
    assert db.fetch_one("SELECT qualification_status FROM companies")["qualification_status"] == "rejected"
