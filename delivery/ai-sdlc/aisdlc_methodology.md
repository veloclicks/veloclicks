# AI-Assisted Software Delivery Lifecycle Methodology

### Introduction and Objective
The objective of this paper is to describe a software delivery lifecycle whereby the build and test are conducted by agents and all other phases are human-lead and AI-assisted. Humans remain in control and need to approve.

### My Approach
When I consider software delivery I separate the *product* from the *process*. I start with the end *product* and then work out what *process* (and tools) I need to get that end product into production. 
<br>
It's a bit like building a car - the end *product* is a car with an engine, chassis, wheels, seats, tested for safety and emmissions, a choice of stereo, a choice of colour etc. etc. The *process* of creating that *product* includes, analysis, design, building of engines, chassis, seats, painting and then of course testing - including testing it works, testing its speed, acceleration, emmissions etc etc. I also need a production line to build the car.
<br>
Developing software is very similar
<br>
In software, the *product* is a system that runs in a production environment. For the sake of argument I'm going to imagine some online retail system running on the cloud, with a user interface for end users to find and purchase items via either a website or using an iPhone app. My fictional system's scope will start with an optional login and searching for product, it finishes once a customer has placed an order and paid for it (it excludes fulfiling and deliverin the order). Like building a car the *process* of building that product also requires analysis, design, build and test and also needs a production-line which we refer to as the CI-CD pipeline.
<br>
The AI-SDLC refers to the *process* of building the *product*
<br>
I consider the *process* of consisting of workstreams and phases. 
<br>
Starting with phases we have:
<br>

| Phase | Description |
|---|---|
| Analyse | Refers to the phase of capturing scope and high level requirements |
| Design | Refers to the phase by the end of which the Functional Specification and Technical Specification is complete |
| Build  | Refers to the phase of developing and unit-testing code |
| Test | Refers to Testing what has been built, there are various types of testing including functional, integration, security, performance, operations, user-acceptance |
| Deploy| THe phase of deploying what has been build and tested into live |
| Operations | the process of operating and supporting the system in live |

<br>
A workstream is a logical group of activities with a specific purpose, often running for the entire lifecycle of the process (ie from Analyse through to Operations). I like to think of there being promary abnd secondary workstreams.
<br>
Primary workstreams are directly related to desigining and building the product itself - thiese workstreams consist of developers, engineers and architects. Secondary workstreams are also crucial to the process but rather than creating the product itself, they provide support. Seconday workstreams include project management and testing (neither plans nor test scripts actually form part of the end product). There are 2 primary workstreams and 5 secondary ones:
<br>

| Primary Workstream | Description |
|---|---|
| `Application` |  I refer to the Application as the software that provides the functionality of the system. The application workstream also has a number of sub-categories, all requiring either development or configuration. This include a User Interface, the core Business Logic, Data and Integration. Traditionally all of these require developers to write some code (e.g. CSS and Javascript for a web User Interface, maybe Java or Python for the Core Business Logic and Integration logic, probably someone to build and design the data entities - but not to install and configre the database ) |
| `Platform` | The Platform is the technical infrastructure and runtime software on which the Application runs in production. It includes infrastructure (servers and networks), operating systems, databases, middleware, runtime services and packaged software (e.g. SAP). It also includes production monitoring, alerting, backup and recovery capabilities. The Platform generally changes less frequently than the Application. Non-production environments, CI/CD pipelines and delivery tooling are covered by the Delivery Infrastructure workstream. |

<br>
There are also 'secondary' workstreams
<br>

| Secondary Workstream | Description |
|---|---|
| `Delivery Infrastructure` | This workstream is responsible for designing, building and maintaining the technical capabilities required to support the delivery of the product (i.e. support the `process` of delivering the `product`). This includes the desing and build f non-production environments, source code and version control management, build and artefact management, CI/CD pipelines, configuration management, deployment automation and development tooling. In the car manufacturing analogy, this workstream is responsible for the factory and production line rather than the car itself. |
| `Programme and Project Management` | When building anything, there always needs to be a project managent stream to focus on plans, dependencies, risks, costs |
| `Testing` | Testing is so important it has both a phase and a workstream. Although testing only starts once something has been built, there is a lot of very specific planning, design and build just to be able to test. For example, performance testing will require its own environmen, its own tooling, test data and test scripts |
| `Change Management` | This is not in scope of this paper but it is an important part of delivery - it refers to preparing the busnies and businsess usert to be able to use and support the new system. For example, training may be reqwuired, additional skills may be required |
| `Service Introduction` | Also not in scope of this paper but also an important part of delivery. Service Introduction refers to deploying the new system safely into production so that it can be managed. This includes training and knowledge transfer to a support and operations team and perhaps consideration of dual-run or informing suppliers etc  |

*NB BELOW THIS LINE NEEDS TO BE REVIEWD*

#### Specifications
In the AI-SDLC I refer to a `Functional Specification` and a `Technical Specification` - broadly these align with the `

### Definitions
| Term | Description |
|---|---|
| `Requirements` | Refers to high-level functional and non-functional requirements captured during Analyse |
| `Non-Functional Requirements` | Quality attributes, operating characteristics and constraints, including technical requirements, volumetrics, security, usability, accessibility and runtime costs. See Non-Functional Requirements below |
| `Specification` | Refers to the Functional and Technical Specifications, which are documented outputs of Design and may be progressively elaborated for successive Application Build increments |
| Functional Specification | The complete functional specification of the system being developed such that one or more agents have all the information they require to write code, unit tests and functional tests. The Functional Specification may be a collection of more than one artefact, including channel-independent functional behaviour and separate channel-specific interaction specifications |
| Technical Specification | The complete technical specification of the system being developed such that one or more agents have all the information required to build and test it. It includes infrastructure, environments, coding standards, design patterns, security, platform, operations architecture, dev ops. The Technical Specification may be a collection of more than one artefact |
| Testing | Refers to all types of testing inclunding unit, functional, integration, performance, security, user-acceptance, operations |
| Functional Testing | Refers to that part of Testing that checks that the code developed meets the Functional Specification. It excludes integration testing against external systems which will be mocked |
| Integration Testing | Refers to that component of Testing that checks that the code developed meets the Functional Specification but also against external systems (these may also be test systems but will not be mocked) |
| Technical Testing | Refers to that component of Testing that checks that the code developed meets the Non-Functional requirements including performance, operability, scalability, security. Techincal Testing is executed against non-functional requirements |
| Analyse-Phase (Analyse) | Refers to the phase of capturing scope and high level requirements |
| Design-Phase (Design) | Refers to the phase by the end of which the Functional Specification and Technical Specification is complete |
| Functional Design | Refers to the method within the Design-Phase by which the Functional Specification is completed |
| Technical Design | Refers to the method within the Design-Phase by which the Technical Specification is completed |
| Build-Phase (Build) | Refers to the phase of developing, unit-testing and functional-testing code |
| Test-Phase (Test) | Refers to Testing excluding unit-testing and functional-testing |
| Build-Agent | An agent that is responsible for all coding (front end, back end, database, integration etc) and unit-testing |
| Functional-Test-Agent | An agent that is respoobsible for all functional-testing within the Build-Phase |
| Platform | Refers to the technical system upon which the application being developed is running. THis usually includes infrastructure, operating system, installed packaged software and libraries. The platform does not generally change very often whereas the aplication being devloped by developers may change on an hourly basis  |

### Purpose

The purpose of this paper is to establish a consistent, lightweight and robust approach to software development for AI-assisted delivery. This includes a comparison of two means of defining the Functional Specification and selecting one such that the Methodology Requirements (below) are met: 1) A use-case-driven approach based on Alistair Cockburn (some deviations allowed and indicated) 2) A common Agile epic–feature–story approach

### Methodology Scope
- The methodology covers the Analyse-Phase, Design-Phase and Application Build (including unit and functional testing) only. 
- Application build includes frontend, business logic, application data models and integration code
- Platform build, Test-Phase (as defined above) and deployment execution are outside the current scope. Technical Design may cover infrastructure, operations and DevOps even where their implementation is outside scope.

### Channel-independent functionality and channel-specific interaction

Specify shared functional behaviour and business rules once, independently of presentation channel wherever possible. Channel-specific interaction specifications are distinct constituent artefacts of the overall Functional Specification, not duplicate specifications of the underlying functionality. A website, mobile application and conversational agent may all use the same use cases and business rules while having different interaction specifications.

| Artefact | Coverage |
|---|---|
| Use cases (or stories and acceptance criteria) | Shared functional behaviour, including normal and exceptional flows |
| Business rules | Shared policies, validation and calculations |
| Web / mobile UX Specification | Page or screen layouts, navigation, page flows, components, visual design, controls, pagination, formatting, error and confirmation messages, loading and empty states, responsive behaviour and accessibility interactions |
| Agent Interaction Specification | Supported requests, conversational flows, clarification behaviour and response presentation |
| Technical Specification | Implementation mechanisms, frameworks, component libraries and interfaces |

Channel-specific functional differences should be specified as additional use cases or extensions rather than duplicating shared behaviour. The relevant interaction specification must provide sufficient detail for the Build-Agent to implement the corresponding frontend without inventing UX decisions. Usability objectives and accessibility constraints are distinct from the interaction specification.

### Methodology Requirements
The methodology must meet the following requirements
- Be designed to support a delivery model whereby an agent does all Build
- The Specification MUST be sufficient to document the full behaviour (functional and non-functional) of the system and support the generation of unit-test and functional-test scripts
- The Specification MUST be signed off by a human, Build cannot proceed until this requirement has been met
- All code must be developed to meet the Specification and no-more
- Tests are required to validate that the code developed meets the Functional Specification - this also means that the Functional Specifiation must be complete and clear-enough for tests to be designed and developed
- The code developed must be verifiable as meeting the Specification by a human and an agent with clear traceability 
- The functional and non-functional
- Code developed must not deliver more functionality than is in the rewquirements
- Functional and Non-Functional requirements must be signed off by a human
- 

### Non-Functional Requirements

As with Functional Requirements, high-level NFRs are captured during Analyse and elaborated during Design. Consider each category and explicitly record where no requirements or constraints apply. NFRs are inputs to both Functional Design and Technical Design; the relationship between NFR categories and design areas is many-to-many. Every NFR must be traceable to the relevant specification artefacts and verification method. Targets and constraints are recorded as requirements; mechanisms for satisfying them are documented in the relevant specification.

| # | NFR category | Requirements coverage | Design coverage | Specification document |
|---|---|---|---|---|
| 1 | Performance | Response times, throughput, processing times | Application and Infrastructure — caching, algorithms, database access patterns, synchronous/asynchronous processing, capacity | Technical Specification |
| 2 | Volumetrics | Users, concurrency, transactions, data volumes and growth | Application and Infrastructure — concurrency, pagination, batch sizes, compute and database capacity, storage and scaling | Technical Specification |
| 3 | Availability and resilience | Availability targets, failure tolerance | Application and Infrastructure — error handling, retries, timeouts, redundancy and failover | Technical Specification |
| 4 | Recoverability | RTO (Recovery Time Objective), RPO (Recovery Point Objective) | Operations — disaster recovery, database backup and restore, recovery procedures | Technical Specification |
| 5 | Security | Confidentiality, integrity, access control | Encryption at rest and in transit, authentication, authorisation, key management, sensitive data handling, network security | Technical Specification (optional separate Security Specification) |
| 6 | Maintainability | Modularity, testability, supportability | Application — coding standards, design patterns, component boundaries; DevOps dependency management tooling | Technical Specification |
| 7 | Operability | Monitoring, fault detection, alerting | Operations Architecture — application logging and error handling, infrastructure and batch monitoring, alerting, operational procedures | Technical Specification |
| 8 | Data retention | Retention, archival, deletion policies | Data Architecture — data lifecycle, purging, backup retention | Technical Specification |
| 9 | Compatibility | Browsers, devices, platforms, external systems | UX, Application and Integration, where applicable | Functional and Technical Specifications |
| 10 | Usability | Learnability, efficiency, task completion | UX — page layouts, navigation and interactions | Functional Specification (UX Specification) |
| 11 | Accessibility | Accessibility standards and assistive technology support | UX and Application — accessible components, keyboard navigation, screen readers, contrast and semantic markup | Functional and Technical Specifications |
| 12 | Runtime costs | Hosting, storage, processing, licensing and service consumption costs | Cost modelling and estimation | Runtime Cost Model |

Usability requirements may include measurable task completion times, success rates or error rates under agreed test conditions. User experience design is not synonymous with usability: page layouts, flows and interactions must be specified even when no usability targets exist. Accessibility requirements may impose specific frontend constraints. The approach to usability verification remains open.

### Technical Specification structure

The following are logical design areas, not mandatory separate documents.

| Design area | Coverage |
|---|---|
| Application Architecture | Application components, responsibilities, interactions, frameworks, coding standards and design patterns |
| Integration Architecture | Interfaces, APIs, protocols and external systems |
| Data Architecture — Data Modelling | Conceptual, logical and physical data models, entities, relationships, data dictionaries and entity lifecycles |
| Data Architecture — Database Platform | Database platform configuration, partitioning, sharding, replication, indexing, tablespaces, storage and backup policies |
| Infrastructure Architecture | Hosting, networking, compute, capacity, scalability and resilience |
| Security Architecture | Authentication, authorisation, encryption, key management, application, data, integration and infrastructure security controls |
| Operations Architecture | Logging, monitoring, batch monitoring, alerting, backup, restore, disaster recovery and operational procedures |
| Environments and DevOps | Development, test, performance test and production environments, CI/CD pipelines, automated quality gates, deployment and rollback mechanisms |

Security cuts across other design areas. A separate Security Specification within the Technical Specification is optional, particularly where complexity or specialist review and sign-off warrants it. The Runtime Cost Model is an additional Design-Phase deliverable outside the Functional and Technical Specifications; technical decisions addressing cost constraints remain in the Technical Specification.

### Application Build readiness — NFR design

Application Build should not be delayed by incomplete design that does not affect the functionality being built. Application Build can be incremental: the specification necessary to develop the relevant application code must be available, while unrelated design may be progressively elaborated. A suitable development environment is needed; the complete infrastructure, database platform, security and operational solutions need not be designed before coding starts.

The following decisions concern readiness to **start** Application Build, not permission to omit applicable requirements or implement affected functionality without sufficient design.

| # | NFR category | Design required before starting Application Build | Justification |
|---|---|---|---|
| 1 | Performance | Application-level decisions, particularly database access patterns and synchronous versus asynchronous processing. Detailed infrastructure design can be deferred. | These application decisions influence code; detailed infrastructure design is needed for Infrastructure Build rather than Application Build. |
| 2 | Volumetrics | High-level requirements; detailed design is not a prerequisite to starting. | Application Build can be staggered and relevant design elaborated ahead of affected functionality. |
| 3 | Availability and resilience | No detailed design prerequisite. | Detailed design is primarily an infrastructure concern and need not delay unrelated application coding. |
| 4 | Recoverability | No. | Primarily infrastructure and operational design. |
| 5 | Security | Application-relevant controls and encryption decisions where they influence code; not the full security model or detailed infrastructure security configuration. | Encryption at rest and in transit, key management and access controls may affect database interactions, integrations and application code. Infrastructure-specific design can be deferred. |
| 6 | Maintainability | Coding standards, design patterns, modularity and testability; detailed dependency management tooling may be deferred. | Developers need consistent code structure and conventions; DevOps tooling need not be complete. |
| 7 | Operability | Initial application logging and error-handling conventions; details may be elaborated progressively. | Developers need application-level conventions, not the complete monitoring, alerting or Operations Architecture. |
| 8 | Data retention | No detailed design prerequisite. | Design can be elaborated before the affected functionality is implemented. |
| 9 | Compatibility | All applicable compatibility constraints; explicitly record if none apply. | Compatibility can directly affect technology selection and application code. |
| 10 | Usability | No mandatory prerequisite, even where usability NFRs exist. Relevant page layouts, flows and interactions are required before corresponding frontend coding. | Based on delivery experience, incomplete usability design or validation would not normally justify delaying Application Build; other activities can proceed. The precise verification approach remains open. |
| 11 | Accessibility | Consider applicable requirements before frontend design; detailed design can be progressively elaborated during Build. Not a mandatory gate to starting Application Build. | Accessibility can influence frontend design and component selection, but incomplete design need not prevent unrelated development. |
| 12 | Runtime costs | Initial understanding desirable; completed Runtime Cost Model not mandatory. | Detailed modelling may unnecessarily delay development, but leaving assessment until the end risks an economically unviable solution. |

These readiness decisions are agreed in principle. The existing Methodology Requirements and human approval gates remain to be reconciled with incremental Application Build readiness in the next review; this section does not independently redefine those gates.

### Comparison of Functional Specification methods

| Purpose | Use-case-driven (Cockburn) | Agile |
|---|---|---|
| Define high-level scope | Hierarchical requirements inventory | Epics |
| Identify functional scope | Use case inventory | Features |
| Specify behaviour | Detailed use cases | User stories and acceptance criteria |
| Specify domain logic | Business rules | Business rules |
| Specify quality and constraints | Non-functional requirements (NFRs) | NFRs |
| Define implementation approach | Technical design | Technical design |
| Verify requirements | Test specification | Test specification |
| Decompose implementation | Tasks | Tasks |

These are broad equivalents, not one-to-one mappings. The high-level requirements inventory is our proposed extension to Cockburn's approach. Agile does not mandate this particular epic–feature–story hierarchy.

#### Artefact definitions

##### Use-case-driven

| Artefact | Purpose |
|---|---|
| High-level requirements inventory | Recursively decomposable catalogue of what the product must provide. |
| Use case inventory | ID, linked requirements, actor, goal and brief description of each use case. |
| Detailed use case | Preconditions, trigger, main success scenario, alternative and exception flows, postconditions and references to applicable rules and NFRs. |
| Business rules | Policies, validation, decisions and detailed calculations governing functional behaviour. |
| NFRs | Quality attributes and constraints. |

The inventory and detailed use cases are successive levels of elaboration of the same use cases. There is no separate mandatory functional requirement or functional specification artefact.

##### Agile

| Artefact | Purpose |
|---|---|
| Epic | Significant product objective or area of work. |
| Feature | Distinct area of functionality contributing to an epic. |
| User story | User need and intended value. |
| Acceptance criteria | Conditions for accepting a story, including normal and exceptional behaviour. |
| Business rules | Policies, validation, decisions and detailed calculations. |
| NFRs | Quality attributes and constraints. |

Rules and NFRs may be embedded in stories or referenced. Shared or complex rules should be recorded once.

##### Common artefacts

| Artefact | Purpose |
|---|---|
| Technical design | Architecture, components, interfaces, data models, infrastructure and implementation decisions. |
| Architecture decision record | Significant decisions, alternatives and rationale. |
| Test specification | Test cases, preconditions, inputs, expected results and traceability. |
| Requirements traceability matrix | Links requirements and behavioural specifications to tests and implementation; may be generated from IDs rather than maintained separately. |
| Implementation tasks | Small, testable units of work. |
| Source code | Implementation of agreed behaviour and design. |
| Automated test code | Executable verification. |
| Test results | Pass/fail outcomes and supporting evidence. |

**The Functional Specification is not necessarily a standalone artefact.** It is the collective specification of functionality captured in one or more artefacts: use cases and business rules in the use-case-driven approach; user stories, acceptance criteria and business rules in Agile. Functional Design is the activity by which this specification is completed. Channel-specific interaction specifications complement the shared functional behaviour. NFRs inform both Functional Design and Technical Design. Technical Design defines the technical implementation.

#### Feature Specification Example 1 — Authentication

#### Use-case-driven

**High-level requirements inventory**

| ID | Requirement |
|---|---|
| REQ-001 | Identity and access management |
| REQ-001.1 | User registration |
| REQ-001.2 | User authentication |
| REQ-001.3 | Account recovery |
| REQ-001.4 | Multi-factor authentication |

**Use case inventory**

| ID | Requirement | Actor | Use case | Brief description |
|---|---|---|---|---|
| UC-001 | REQ-001.1 | Visitor | Register account | Create an account. |
| UC-002 | REQ-001.2 | User | Log in | Authenticate an existing user. |
| UC-003 | REQ-001.3 | User | Reset password | Recover account access. |
| UC-004 | REQ-001.4 | User | Verify identity | Authenticate using a second factor. |

**Detailed use case UC-003 — Reset password**

Actor: Registered user. Trigger: Forgotten password. Precondition: Recovery service available.

Main success scenario:

1. User requests a reset.
2. System requests an email address.
3. User submits the address.
4. System generates and sends a reset link and displays a generic confirmation.
5. User follows the link and enters a new password.
6. System validates the token and password against BR-001–003.
7. System updates the password and invalidates the token.
8. System confirms completion.

Alternative flows: 4a unregistered address — display the same confirmation (BR-004); 4b delivery failure — record securely and follow agreed recovery procedure; 6a expired token — reject and offer a new request; 6b used token — reject; 6c invalid password — display policy and request replacement.

Postconditions: New password effective; old password invalid; token cannot be reused. Applicable NFRs: NFR-001–006.

#### 4.2 Agile

**Epic EP-001 — Identity and access management:** Enable secure registration, authentication and recovery.

| Feature ID | Feature |
|---|---|
| FEAT-001 | User registration |
| FEAT-002 | User authentication |
| FEAT-003 | Account recovery |
| FEAT-004 | Multi-factor authentication |

**User stories for FEAT-003**

| ID | User story |
|---|---|
| US-001 | As a user, I want to request a password reset so I can recover access. |
| US-002 | As a user, I want to receive a secure reset link so I can verify control of my email. |
| US-003 | As a user, I want to set a new password so I can regain access. |
| US-004 | As a user, I want a replacement link if my existing link has expired. |

**Acceptance criteria**

- US-001: Registered addresses initiate recovery; registered and unregistered addresses receive identical confirmation (BR-004).
- US-002: Link expires according to BR-001, is single-use according to BR-002, and delivery failures are handled securely.
- US-003: Password satisfies BR-003; invalid, expired or used tokens are rejected; successful reset invalidates old password and token.
- US-004: Expired link is rejected and user can initiate another request.

Applicable NFRs: NFR-001–006.

#### 4.3 Common business rules

| ID | Rule |
|---|---|
| BR-001 | Reset tokens expire after 30 minutes. |
| BR-002 | Reset tokens may be used once. |
| BR-003 | Passwords contain at least 15 characters. |
| BR-004 | Reset responses must not disclose whether an account exists. |

#### 4.4 Common NFRs

| ID | Category | Requirement |
|---|---|---|
| NFR-001 | Security | Encrypt authentication traffic in transit. |
| NFR-002 | Security | Passwords must not be stored in plaintext or recoverable form. |
| NFR-003 | Security | Passwords and reset tokens must not appear in logs. |
| NFR-004 | Security | Protect authentication endpoints against excessive request rates. |
| NFR-005 | Performance | Login completes within 500 ms at the 95th percentile under agreed load. |
| NFR-006 | Availability | Authentication achieves 99.9% monthly availability. |

#### 4.5 Common technical design

Illustrative decisions: TLS, Argon2id password hashing, storage of reset token digests rather than plaintext, and rate limiting. Passwords should be hashed rather than reversibly encrypted. A mandated algorithm is a technical constraint; otherwise its selection is a design decision.

### 5. Example 2 — AI Coach and cardiac decoupling

#### 5.1 Use-case-driven

**High-level requirements inventory**

| ID | Requirement |
|---|---|
| REQ-002 | AI Coach |
| REQ-002.1 | Workout analysis |
| REQ-002.1.1 | Fatigue analysis |
| REQ-002.1.2 | Interval analysis |
| REQ-002.1.3 | Progress tracking |
| REQ-002.2 | Training planning |
| REQ-002.2.1 | Rider assessment |
| REQ-002.2.2 | Plan generation |
| REQ-002.2.3 | Plan adaptation |
| REQ-002.3 | Real-time coaching |

**Use case inventory**

| ID | Requirement | Actor | Use case | Brief description |
|---|---|---|---|---|
| UC-005 | REQ-002.1.1 | Rider | Assess workout fatigue | Assess fatigue during a completed activity. |
| UC-006 | REQ-002.1.2 | Rider | Review intervals | Assess interval execution. |
| UC-007 | REQ-002.1.3 | Rider | Review progress | Assess performance changes. |
| UC-008 | REQ-002.2.1 | Rider | Assess capabilities | Identify strengths and weaknesses. |
| UC-009 | REQ-002.2.2 | Rider | Create training plan | Generate a personalised plan. |
| UC-010 | REQ-002.2.3 | Rider | Adapt training plan | Adjust training to progress and constraints. |
| UC-011 | REQ-002.3 | Rider | Receive live coaching | Receive guidance during an activity. |

**Detailed use case UC-005 — Assess workout fatigue**

Actor: Rider. Trigger: Requests fatigue analysis. Precondition: Completed activity available.

Main success scenario:

1. Rider selects a completed activity.
2. System retrieves the activity and associated streams.
3. System checks eligibility against BR-005.
4. System calculates cardiac decoupling according to BR-007.
5. System presents the result and interpretation.

Alternative flows: 3a missing HR; 3b missing power; 3c insufficient duration; 3d insufficient data quality. In each case explain the limitation and do not report an unavailable result as zero (BR-006).

Postcondition: Rider receives an assessment or explanation of unavailability. Applicable NFRs: NFR-007–010.

#### 5.2 Agile

**Epic EP-002 — AI Coach:** Improve rider performance through personalised coaching.

| ID | Feature |
|---|---|
| FEAT-005 | Workout analysis |
| FEAT-006 | Training planning |
| FEAT-007 | Real-time coaching |

**User stories for FEAT-005**

| ID | User story |
|---|---|
| US-005 | As a rider, I want to select a completed workout for analysis. |
| US-006 | As a rider, I want to understand my aerobic fatigue during a workout. |
| US-007 | As a rider, I want to understand how well I executed my intervals. |
| US-008 | As a rider, I want to understand how my performance changes over time. |

**Acceptance criteria for US-006**

- Given an eligible activity (BR-005), calculate cardiac decoupling according to BR-007.
- Given missing HR or power, insufficient duration or inadequate data quality, explain why the result is unavailable (BR-006).
- Given a valid result, present the percentage and appropriate interpretation.

Applicable NFRs: NFR-007–010.

#### 5.3 Common business rules

| ID | Rule |
|---|---|
| BR-005 | Report decoupling only for activities satisfying agreed eligibility criteria. |
| BR-006 | Never represent an unavailable calculation as zero. |
| BR-007 | Calculate cardiac decoupling according to the detailed rule below. |

**BR-007 — Cardiac decoupling calculation**

Purpose: Quantify the change in the relationship between power and heart rate.

Inputs: timestamped power and HR streams, activity duration.

1. Exclude the first 15 minutes.
2. Exclude stationary periods and invalid samples.
3. Divide remaining eligible duration into two equal halves.
4. Calculate time-weighted average power and HR for each half.
5. Calculate efficiency factor EF = average power / average HR.
6. Calculate decoupling (%) = 100 × (EF1 − EF2) / EF1.

| Metric | First half | Second half |
|---|---:|---:|
| Average power | 170 W | 170 W |
| Average HR | 130 bpm | 140 bpm |
| EF | 1.307692 | 1.214286 |

Expected result: **7.14%** (rounding only at output).

Before implementation, agree minimum duration, missing-data handling, zero-power treatment, stream alignment, denominator validity, rounding and interpretation thresholds.

This is a detailed business/calculation rule, referenced by UC-005 or US-006. No additional standalone functional specification document is necessary for this rule. It specifies the calculation independently of programming language or storage.

#### 5.4 Common NFRs

| ID | Category | Requirement |
|---|---|---|
| NFR-007 | Operational cost | No additional scheduled database queries without approval. |
| NFR-008 | Operational cost | Operate within agreed computational cost budget. |
| NFR-009 | Performance | Complete analysis within agreed response-time threshold. |
| NFR-010 | Reliability | Identical input and configuration produce reproducible numerical results. |

#### 5.5 Common technical design

Illustrative decisions: deterministic Python calculation, reuse existing streams, persist metrics in session analysis, provide numerical results to the AI coach for interpretation rather than delegating calculation to the language model.

### 6. Classification of requirements

Classification depends on purpose, not length or complexity.

| Example | Classification | Artefact |
|---|---|---|
| Reset password | Functional behaviour | Use case or story |
| Minimum password length | Domain/security policy | Business rule |
| Reject invalid password | Functional behaviour | Alternative flow or acceptance criteria |
| Reset token expiry | Policy | Business rule |
| Calculate cardiac decoupling | Functional behaviour | Use case step or acceptance criteria |
| Exact decoupling formula | Detailed calculation rule | Business rule |
| No recoverable passwords | Security | NFR |
| 500 ms response | Performance | NFR |
| 99.9% availability | Availability | NFR |
| No unapproved scheduled queries | Operational constraint | NFR |
| Select Argon2id or Python | Implementation decision | Technical design |

Business rules can be simple statements or detailed mathematical, tabular or algorithmic specifications. Complex rules can be referenced from use cases or stories. NFR categories include security, performance, availability, reliability, scalability, maintainability, usability, recoverability and operational cost. Security-related behaviour can also be functional; classify by purpose and record once. Technical design is not functional design.

### 7. Testing and AI agents

#### 7.1 Sources of test cases

| Test type | Use-case-driven source | Agile source |
|---|---|---|
| Functional | Main success scenarios | Acceptance criteria |
| Exception handling | Alternative flows | Acceptance criteria |
| Boundary and validation | Business rules | Business rules |
| Calculation accuracy | Business rules | Business rules |
| Security, performance, availability | NFRs | NFRs |
| Component and integration | Technical design | Technical design |

#### 7.2 Example test specification

| ID | Use-case source | Agile source | Test input/scenario | Expected result |
|---|---|---|---|---|
| TC-001 | UC-003 main flow | US-003 criteria | Valid reset token and valid password | Password updated; old password and token invalid |
| TC-002 | BR-003, UC-003 6c | BR-003, US-003 | 14-character password | Rejected |
| TC-003 | BR-003, UC-003 step 6 | BR-003, US-003 | 15-character otherwise valid password | Accepted |
| TC-004 | NFR-002 | NFR-002 | Inspect stored test credentials and storage design | Approved one-way hashing; no recoverable passwords |
| TC-005 | UC-005 3a | US-006 criteria | Missing HR stream | Calculation unavailable, not zero |
| TC-006 | BR-007 | BR-007 | Eligible halves: 170 W each, HR 130 and 140 bpm | 7.14% to two decimal places |
| TC-007 | NFR-007 | NFR-007 | Compare scheduled jobs and observed query activity against baseline | No unapproved additional scheduled queries |

These examples are not a complete test suite. Each test should specify preconditions, fixtures, steps, expected results and source IDs. NFR tests require agreed measurement conditions and thresholds.

#### 7.3 Test agent inputs and outputs

The test design agent consumes approved use cases or stories and acceptance criteria, referenced business rules, applicable NFRs, and technical design for component/integration tests. It also needs suitable test data, environment constraints and independently derived expected results.

It produces a test specification, test data/fixtures and requirements coverage matrix. Automated test code is then implemented and executed, producing test results and evidence.

Derive and approve functional test specifications before implementation. Technical tests may be elaborated after technical design. Do not derive expected results solely from generated implementation code. An independent assurance agent reviews coverage, boundary cases, expected results, NFR compliance and evidence. Unresolved requirements or missing test oracles must be flagged rather than invented.

### 8. Assessment and recommendation

| Consideration | Use-case-driven | Agile |
|---|---|---|
| End-to-end behaviour | Cohesive scenarios | May span several stories |
| Exceptions | Structured alternative flows | Stories and acceptance criteria |
| Complex logic | Referenced business rules | Referenced rules or criteria |
| Incremental delivery | Slice use cases into tasks | Backlog decomposition |
| Traceability | Explicit IDs and links | Explicit IDs and links |
| AI implementation context | Cohesive behavioural specification | May require assembling stories |

Both approaches can support complete specifications and iterative delivery. Prefer the use-case-driven approach for this AI-SDLC, extended with a hierarchical high-level requirements inventory.

The requirements artefacts are:

1. High-level requirements inventory.
2. Use case inventory.
3. Detailed use cases.
4. Business rules (including detailed calculations).
5. Non-functional requirements.

Elaborate scope broadly upfront, then progressively specify selected functionality. Agree behaviour, rules, constraints, technical design and test expectations before implementation. Deliver small increments and independently verify them against the approved specification. Maintain traceability in Git without duplicating requirements.

AI reduces implementation time but does not eliminate the need for domain decisions, approval or verification. Cohesive use cases help agents understand end-to-end behaviour and exceptions. This is iterative delivery, not waterfall.

### 9. Reference and methodological notes

Alistair Cockburn, *Writing Effective Use Cases*, Addison-Wesley, 2001; particularly the requirements hub-and-spoke discussion and section 17.5, Use Cases to Test Cases.

This is an adaptation, not a strict reproduction of Cockburn's methodology. The high-level requirements inventory, explicit AI test-agent workflow, test-first approval and traceability matrix are proposed AI-SDLC additions. The Agile comparison is a common decomposition pattern, not a mandated Scrum artefact hierarchy.

All example policies, calculations, thresholds and technical decisions are illustrative and require approval before implementation. This paper defines a delivery approach; it does not authorise product changes.
