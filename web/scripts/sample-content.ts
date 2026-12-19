import type { ResumeContent } from "../src/lib/types";

/** Generic, fictional content for local seed data (worker/render/sample.py has the same idea). */
export const SAMPLE_CONTENT: ResumeContent = {
  summary:
    "Data analyst with 3+ years of experience turning raw operational data into reports and dashboards that guide business decisions. Comfortable across SQL, Python and BI tools, and used to working with finance, operations and engineering teams.",
  experience: [
    {
      title: "Data Analyst II",
      bullets: [
        "Built SQL reporting views over transaction data that cut monthly close reporting time by 30%.",
        "Automated data quality checks in Python, reducing reconciliation errors by 40% across monthly cycles.",
        "Designed Tableau dashboards used by leadership to track weekly operating metrics.",
      ],
    },
    {
      title: "Data Analyst",
      bullets: [
        "Consolidated CRM and ERP extracts into a single reporting model covering 50+ source tables.",
        "Created Power BI reports for stakeholder reviews, shortening review cycles by 25%.",
      ],
    },
    {
      title: "Junior Data Analyst",
      bullets: ["Wrote and tuned PostgreSQL queries for recurring reports, reducing runtime by 30%."],
    },
  ],
  projects: [
    {
      name: "Sales Performance Dashboard",
      tech: "SQL, Python, Power BI",
      bullets: ["Modeled campaign and sales data to highlight regional trends for quarterly planning."],
    },
  ],
  skills: [
    { category: "Languages", items: "SQL, Python, Bash" },
    { category: "BI & Visualization", items: "Power BI, Tableau, Excel, Looker" },
    { category: "Data Platforms", items: "PostgreSQL, Snowflake, BigQuery, AWS Redshift" },
  ],
  certifications: ["AWS Certified Data Analytics – Specialty"],
};
