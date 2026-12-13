# Source and provider policy

Search and feed entries supply leads. Each publisher needs an identified operator, permitted acquisition path and retention terms. Record scope, publisher attribution, rights, terms URL, review end date and operational contact. Use a narrow HTTPS path where possible. Cross-origin redirects and unapproved hosts are excluded from acquisition. A disabled or expired source is excluded from public results.

## Initial leads

| Lead | Evidence | Decision |
| --- | --- | --- |
| Ministry of Science recruitment portal | Public browser lookup of `amriye.msrt.ir` and the ministry robots URL was inaccessible in this session. Historical guides refer to the portal. | Review pending. |
| ISNA | The app's direct client fetched robots and the science RSS feed with HTTP 200. The single-feed probe retained a link count and hash. The homepage probe found no publisher-policy reference. | RSS discovery verified. Ongoing crawling and evidence storage remain under review. [Science feed](https://www.isna.ir/rss/tp/536) |
| Iran Estekhdam | Search surfaced a third-party copy of archival materials. | Review pending. No production ingestion. |
| Brave Search | Official API documents GET authentication and country parameters. Standard terms restrict durable storage of results. | Disabled. Confirm operator/account eligibility, pricing, and express storage rights before enabling. [API reference](https://api-dashboard.search.brave.com/api-reference/web/search/get) · [Terms](https://api-dashboard.search.brave.com/documentation/resources/terms-of-service) |

Persistent metadata currently excludes raw response bodies. A source should explicitly permit retaining and displaying factual title/date evidence. Automatic publication starts disabled for each source. Establish extraction accuracy across representative, permitted notices before enabling it.
