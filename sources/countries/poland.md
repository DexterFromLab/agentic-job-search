# Poland

General orientation for searching in Poland. Laws, portals and terms of use change: check the current state before relying on any detail, and confirm the candidate's own situation with them.

## Where jobs are published

| Source type | Notes |
|---|---|
| Employer careers pages and their job boards | Many international and tech employers use applicant tracking systems with public boards (`ajs sources list`). Shared-service centres and large corporations often use enterprise systems without a public API: read the page or ask the user. |
| National general job boards | The largest volume of offers across all fields. Treat hits as leads and confirm on the employer's page; check each board's terms before any automated access. |
| Tech-specific job boards | Common for software and IT; offers often state a salary range and contract type. Some show a monthly equivalent next to an hourly rate: read which field is which (see [salary-units.md](../salary-units.md)). |
| Public employment service | County labour offices (*powiatowe urzędy pracy*) publish offers through a central government job-offer database; useful for local, manual, administrative and entry-level work, and for internship programmes. |
| Public sector | Civil-service and local-government vacancies are announced on official government pages and the institutions' public information bulletins. |
| Recruitment and temporary-work agencies | Very active in IT, logistics, manufacturing and shared services. Record the agency as `agency`; a confidential client is not a company match. |
| Professional networks | The user only, in their own browser. |

## Conventions

- **Contract types** matter as much as the amount: employment contract (*umowa o pracę*, `employment`), business-to-business contracting by a sole trader (`b2b`), and civil-law contracts (*umowa zlecenie*, *umowa o dzieło*; record as `contractor` or `other` and say which in `notes`). Ask the candidate which they accept; record it in `compensation.contract_types`.
- **Salary**: usually monthly. Employment contracts are normally quoted gross (*brutto*); B2B rates are commonly quoted net of VAT (*netto + VAT*), monthly, daily or hourly. Record exactly what the posting states.
- **Pay transparency**: EU rules on pay transparency (Directive (EU) 2023/970) require pay information for applicants; check how and from when the national law applies.
- **CV**: one or two pages; a photo is optional. Some employers still ask for a personal-data processing consent clause at the bottom of the CV (*klauzula RODO*); add it only when the offer asks, in the wording it gives.
- **Language**: Polish for most local roles; English is common in IT and international companies. Write documents in the language of the offer unless the user decides otherwise.
- **Notice periods** on employment contracts depend on length of service; ask the candidate for theirs and record it in `standard_answers`.
