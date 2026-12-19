"""Generic, fictional resume content for previews and tests (web/scripts/sample-content.ts has the same kind of data for seeding)."""

SAMPLE_CONTENT = {
    "summary": "**Data analyst** with 3+ years of experience turning raw operational data into reports and dashboards "
               "that guide business decisions. Comfortable across **SQL**, **Python** and BI tools, and used to "
               "working with finance, operations & engineering teams.",
    "experience": [
        {"title": "Data Analyst II", "bullets": [
            "Built SQL reporting views over transaction data that cut monthly close reporting time by **30%**.",
            "Automated data quality checks in **Python**, reducing reconciliation errors by 40% across monthly cycles.",
            "Designed **Tableau** dashboards used by leadership to track weekly operating metrics ($5M+ revenue).",
        ]},
        {"title": "Data Analyst", "bullets": [
            "Consolidated CRM and ERP extracts into a single reporting model covering 50+ source tables.",
            "Created **Power BI** reports for stakeholder reviews, shortening review cycles by 25%.",
        ]},
        {"title": "Junior Data Analyst", "bullets": [
            "Wrote and tuned PostgreSQL queries for recurring reports, reducing runtime by 30% (C# & R_scripts #1).",
        ]},
    ],
    "projects": [
        {"name": "Sales Performance Dashboard", "tech": "SQL, Python, Power BI",
         "bullets": ["Modeled campaign and sales data to highlight regional trends for quarterly planning."]},
    ],
    "skills": [
        {"category": "Languages", "items": "SQL, Python, Bash, C#"},
        {"category": "BI & Visualization", "items": "Power BI, Tableau, Excel, Looker"},
        {"category": "Data Platforms", "items": "PostgreSQL, Snowflake, BigQuery, AWS Redshift"},
    ],
    "certifications": ["AWS Certified Data Analytics – Specialty"],
}

SAMPLE_PROFILE = {
    "full_name": "Alex Sample", "phone": "+1 555 010 0000", "email": "alex@example.com",
    "linkedin_url": "https://www.linkedin.com/in/alex-sample/",
    "work_history": [
        {"company": "Acme Corp", "title_override": "", "location": "Austin, TX", "dates": "May 2025 -- Present"},
        {"company": "Globex", "title_override": "", "location": "Dallas, TX", "dates": "Jun 2023 -- Apr 2025"},
    ],
    "education": [
        {"school": "State University", "degree": "M.S. Business Analytics", "location": "Denton, TX", "dates": "Aug 2021 -- May 2023"},
    ],
}
