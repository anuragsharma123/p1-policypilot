```mermaid
---
title: Policy Pilot
---

flowchart TB
    subgraph Sources
        Law["Law/Regulations<br/>data/real/regulations/"]        
        Corpus["Corpus<br/>data/corpus/(document files)"]
        ChangeFeed["ChangeFeed(Events)<br/>changes/release-*/"]
        Registry["Registry<br/>data/registry/dms_export.csv"]
        CaseDB[("Bank DB <br/>data/db/**<br/> customer , case , dispute")]
        Calendar["Calendar<br/>data/real/calendar/ (holidays)"]
    end
    subgraph Ingest["Ingestion Pipeline (M1)"]
        Walk["Walk through files (SHA256)<br/>Corpus , Law , Releases"] 
        Classify["Classify by Path <br/>Rule 7"]
        ReadHeader["Read Header per format <br/>docx, pdf, md, html, eml ( xlsx, pptx: No Reader)"]
        Normalize["Normalize Data<br/>Dates, Version numbers, Key Aliases"]
        Reconcile["Source of Truth<br/>change feed > header > registry. Supersedes claim"] 
        LinkVersions["Link Versions <br/> Doc type, Valid_to , versions(supersedes)<br/>match files -> versions (Rule 11)"]
    end

    subgraph Store
        KnowledgeDB[("Reconciled Data From M1 and M2 <br/> eg. physical_file, document, versions (M1), chunks and vectors(M2).")]
    end

    subgraph Changes["Change Processing (M5)"]
        ChangeProcessor["Change Processor <br/>Upsert, Retire, Delete"]
    end      

    subgraph AgentFlow["Agentic Flow (M3)"]
        Questions["Question + as_of"]
        CreateAgent["create_agent, Haiku/Sonnet"]
        Tools["search_policies<br>query_cases (planned)<br>business_days (planned)"]
        QuoteCheck("Prediction → quote check vs cited version")
        Predictions[/predictions.jsonl/]
    end

    Quarantine[/"quarantine + review"/]
    ReconLog[/"reconciliation log"/]
    ChunkEmbed["Chunks + Vectors (M2)<br/> read body → blocks → chunk at a heading or ~300 words → embed heading path + text"]
      


    Corpus --> Walk
    Law --> Walk
    Walk --> Classify
    Classify --> ReadHeader
    ReadHeader --> Normalize
    Normalize --> Reconcile
    Reconcile --> LinkVersions
    Reconcile --> ReconLog
    Classify --> |unknown| Quarantine
    Registry --> Reconcile
    LinkVersions --> KnowledgeDB
    KnowledgeDB -->|versions| ChunkEmbed
    ChunkEmbed -->|chunks| KnowledgeDB
    ChangeFeed --> ChangeProcessor
    ChangeProcessor --> |upsert files| Walk
    ChangeProcessor --> |events dates| Reconcile
    ChangeProcessor --> |Retire/Delete| KnowledgeDB
    Questions --> CreateAgent
    CreateAgent <--> |loop: call tool, get result| Tools   
    Tools       --> |search_policies: in-force chunks| KnowledgeDB
    Tools       --> |"query_cases (planned) M3b"| CaseDB
    Tools       --> |"business_days (planned), M3b"| Calendar
    CreateAgent       --> |final Prediction| QuoteCheck
    QuoteCheck  --> |read the cited version's chunks| KnowledgeDB  
    QuoteCheck  --> Predictions
```

### Example trace: CPS-SOP-211 v1 through the pipeline

***identify -> extract → clean → decide → connect***

- <b>Walk</b> -> all the files with SHA256 (find where CPS-SOP-211 sits : sharepoint/Disputes Ops Library/Procedures/_Versions/CPS-SOP-211 Provisional Credit v1.docx)

- <b>Classify</b> -> Identify the known and unknown path (Is official doc or not). 

- <b>ReadHeader</b> -> Parse Each file to fetch its meta info (Document ID CPS-SOP-211, Version 1.0, Effective Date 2023-06-05, Replaces DOP-211)

- <b>Normalize</b> -> save all data in similar format (date format, version number format)

- <b>Reconcile</b> -> for one version picks its final value from ingestion(version 1, effective 2023-06-05 (agrees with the header, so nothing to log)).

- <b>Link Version</b> -> Update all the right data like each files version , valid_to which would next version valid from , makes the supersede claim to right file. Here supersedes_version_id → DOP-211 v2; DOP-211 v2 valid_to = 2023-06-05.       

DOP-xxx → CPS-SOP-xxx link comes from the CPS-SOP header field Replaces (present on all 37 CPS-SOP files). LinkVersions links to the latest version of the replaced doc_id. 