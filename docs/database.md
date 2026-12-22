# Database

The application reads `data/database/deccan_hr.sqlite`. The owner confirms that the employee and HR records are fabricated project data and approved for public publication. The project also includes `data/source/schema.sql`. The schema has no employee records. The handbook at `data/source/handbook.pdf` was authored for this project and is owner-approved for publication.

Business readers open SQLite in URI read-only mode. `access_rules` stores table scopes; `employees.manager_id` defines manager reporting relationships. Audit events use a separate connection because the business handle is read-only. Audit fields omit the original question and returned record values. The owner’s publication approval does not change the application’s data-access rules or make this a production HR system. See [security.md](security.md) for the access-control model.
