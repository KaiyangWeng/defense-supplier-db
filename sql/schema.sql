-- =============================================================================
-- Defense Manufacturing Supplier-Matching Database: schema (issue #7)
-- CS3200 Group 17, MySQL 8.0.16+ (CHECK constraints are enforced from 8.0.16)
--
-- Run this file first, then: python etl/load.py
--
-- Design rules used throughout:
--   * Column names match the CSV headers in data/processed/, so etl/load.py
--     needs no renaming. CSV columns missing from a table are skipped by the loader.
--   * Every code (NAICS, PSC, agency, office, ZIP, CAGE, UEI) is VARCHAR, never INT,
--     so leading zeros survive (agency 097, ZIP 01756).
--   * Money is DECIMAL(15,2). Negative values are allowed where the real data has
--     deobligations (award_transaction.obligation, subaward.amount).
--   * True/false flags are TINYINT(1) with CHECK (x IN (0, 1)).
--   * Every table has data_source. Tables that hold only one kind of data are
--     locked to it ('REAL' or 'MOCK'), so mock rows can never be labeled real.
--   * InnoDB automatically indexes every foreign-key column.
--
-- 19 tables in 4 groups:
--   reference:   naics_code, psc, agency, contracting_office, certification, capability
--   companies:   company, company_sam, company_naics, company_certification, company_capability
--   spending:    contract_award, award_transaction, subaward
--   matching:    opportunity, opportunity_cert_requirement,
--                opportunity_capability_requirement, opportunity_itar, bid
-- =============================================================================

CREATE DATABASE IF NOT EXISTS defense_supplier_db;
USE defense_supplier_db;

-- Drop in reverse dependency order so the script can be re-run.
DROP TABLE IF EXISTS bid;
DROP TABLE IF EXISTS opportunity_itar;
DROP TABLE IF EXISTS opportunity_capability_requirement;
DROP TABLE IF EXISTS opportunity_cert_requirement;
DROP TABLE IF EXISTS opportunity;
DROP TABLE IF EXISTS subaward;
DROP TABLE IF EXISTS award_transaction;
DROP TABLE IF EXISTS contract_award;
DROP TABLE IF EXISTS company_capability;
DROP TABLE IF EXISTS company_certification;
DROP TABLE IF EXISTS company_naics;
DROP TABLE IF EXISTS company_sam;
DROP TABLE IF EXISTS company;
DROP TABLE IF EXISTS capability;
DROP TABLE IF EXISTS certification;
DROP TABLE IF EXISTS contracting_office;
DROP TABLE IF EXISTS agency;
DROP TABLE IF EXISTS psc;
DROP TABLE IF EXISTS naics_code;


-- =============================================================================
-- 1. Reference tables
-- =============================================================================

-- 2022 NAICS industry codes (Census), 2- to 6-digit, as a hierarchy:
-- 332710 -> 33271 -> 3327 -> 332 -> 31-33. parent_code points back into this table.
CREATE TABLE naics_code (
    naics_code   VARCHAR(6)   NOT NULL,
    title        VARCHAR(150) NOT NULL,
    level        TINYINT      NOT NULL,
    parent_code  VARCHAR(6)   NULL,          -- NULL for the 20 top-level sectors
    description  TEXT         NULL,          -- 154 codes have no description text
    in_scope     TINYINT(1)   NOT NULL DEFAULT 0,  -- 1 for our 5 project codes
    data_source  VARCHAR(4)   NOT NULL DEFAULT 'REAL',
    PRIMARY KEY (naics_code),
    CONSTRAINT fk_naics_parent FOREIGN KEY (parent_code) REFERENCES naics_code (naics_code),
    CONSTRAINT chk_naics_level CHECK (level BETWEEN 2 AND 6),
    CONSTRAINT chk_naics_in_scope CHECK (in_scope IN (0, 1)),
    CONSTRAINT chk_naics_source CHECK (data_source = 'REAL')
);

-- Product or Service Codes: what was actually bought on a contract.
CREATE TABLE psc (
    psc_code         VARCHAR(4)   NOT NULL,
    psc_description  VARCHAR(150) NOT NULL,
    is_service       TINYINT(1)   NOT NULL,
    is_it            TINYINT(1)   NOT NULL,
    data_source      VARCHAR(4)   NOT NULL DEFAULT 'REAL',
    PRIMARY KEY (psc_code),
    CONSTRAINT chk_psc_service CHECK (is_service IN (0, 1)),
    CONSTRAINT chk_psc_it CHECK (is_it IN (0, 1)),
    CONSTRAINT chk_psc_source CHECK (data_source = 'REAL')
);

-- DoD sub-agencies (Army, Navy, Air Force, DLA, ...).
-- parent_agency_code/name are always 097 / Department of Defense; kept as
-- descriptive columns rather than a one-row parent table.
CREATE TABLE agency (
    agency_code         VARCHAR(4)  NOT NULL,
    agency_name         VARCHAR(80) NOT NULL,
    parent_agency_code  VARCHAR(3)  NOT NULL,
    parent_agency_name  VARCHAR(80) NOT NULL,
    data_source         VARCHAR(4)  NOT NULL DEFAULT 'REAL',
    PRIMARY KEY (agency_code),
    CONSTRAINT chk_agency_source CHECK (data_source = 'REAL')
);

-- Contracting offices that awarded our contracts; each belongs to one sub-agency.
CREATE TABLE contracting_office (
    office_code  VARCHAR(6)  NOT NULL,
    office_name  VARCHAR(80) NOT NULL,
    agency_code  VARCHAR(4)  NOT NULL,
    data_source  VARCHAR(4)  NOT NULL DEFAULT 'REAL',
    PRIMARY KEY (office_code),
    CONSTRAINT fk_office_agency FOREIGN KEY (agency_code) REFERENCES agency (agency_code),
    CONSTRAINT chk_office_source CHECK (data_source = 'REAL')
);

-- Certifications a shop can hold (AS9100, ISO 9001, ITAR registration, CMMC, Nadcap). MOCK.
CREATE TABLE certification (
    certification_code  VARCHAR(12)  NOT NULL,
    certification_name  VARCHAR(80)  NOT NULL,
    issuing_body        VARCHAR(80)  NOT NULL,
    validity_months     SMALLINT     NOT NULL,
    data_source         VARCHAR(4)   NOT NULL DEFAULT 'MOCK',
    PRIMARY KEY (certification_code),
    CONSTRAINT chk_cert_validity CHECK (validity_months > 0),
    CONSTRAINT chk_cert_source CHECK (data_source = 'MOCK')
);

-- Manufacturing processes (5-axis milling, CNC turning, anodizing, CMM inspection, ...). MOCK.
CREATE TABLE capability (
    capability_code  VARCHAR(12) NOT NULL,
    capability_name  VARCHAR(60) NOT NULL,
    category         VARCHAR(20) NOT NULL,
    data_source      VARCHAR(4)  NOT NULL DEFAULT 'MOCK',
    PRIMARY KEY (capability_code),
    CONSTRAINT chk_capability_category
        CHECK (category IN ('machining', 'finishing', 'inspection', 'joining')),
    CONSTRAINT chk_capability_source CHECK (data_source = 'MOCK')
);


-- =============================================================================
-- 2. Companies
-- =============================================================================

-- One row per company, identified by UEI (never by name).
-- Holds BOTH real companies (USAspending/SAM) and mock Massachusetts shops
-- (UEIs MOCK00000001-MOCK00000080), told apart by data_source.
-- parent_uei is NOT a foreign key: 288 parent companies are not in this table.
CREATE TABLE company (
    uei                    VARCHAR(12)  NOT NULL,
    company_name           VARCHAR(150) NOT NULL,
    parent_uei             VARCHAR(12)  NULL,
    parent_name            VARCHAR(150) NULL,
    cage_code              VARCHAR(5)   NULL,
    city                   VARCHAR(60)  NOT NULL,
    state_code             VARCHAR(2)   NOT NULL,
    zip5                   VARCHAR(5)   NOT NULL,
    country_code           VARCHAR(3)   NOT NULL,
    is_ne_prime_recipient  TINYINT(1)   NOT NULL DEFAULT 0,
    is_ne_subawardee       TINYINT(1)   NOT NULL DEFAULT 0,
    data_source            VARCHAR(4)   NOT NULL,
    PRIMARY KEY (uei),
    INDEX idx_company_state (state_code),
    CONSTRAINT chk_company_prime CHECK (is_ne_prime_recipient IN (0, 1)),
    CONSTRAINT chk_company_sub CHECK (is_ne_subawardee IN (0, 1)),
    CONSTRAINT chk_company_source CHECK (data_source IN ('REAL', 'MOCK'))
);

-- SAM.gov registration details for 713 real New England companies (one-to-one with company).
-- Kept separate: it comes from a different source and covers only some companies.
-- primary_naics is NOT a foreign key: one value (333314) is an older 2017 NAICS code.
-- sba_business_types is a semicolon-separated list as delivered by SAM.gov; no query uses it.
CREATE TABLE company_sam (
    uei                           VARCHAR(12)  NOT NULL,
    sam_cage_code                 VARCHAR(5)   NOT NULL,
    sam_legal_name                VARCHAR(150) NOT NULL,
    registration_status           VARCHAR(10)  NOT NULL,
    registration_expiration_date  DATE         NOT NULL,
    sam_state                     VARCHAR(2)   NOT NULL,
    sam_city                      VARCHAR(60)  NOT NULL,
    entity_structure              VARCHAR(60)  NOT NULL,
    organization_structure        VARCHAR(40)  NULL,
    primary_naics                 VARCHAR(6)   NULL,
    small_for_primary_naics       CHAR(1)      NULL,   -- Y, N, or E (meaning unconfirmed)
    business_types                VARCHAR(500) NULL,
    sba_business_types            VARCHAR(500) NULL,
    evs_source                    VARCHAR(5)   NULL,
    dnb_open_data                 CHAR(1)      NULL,
    is_manufacturer               TINYINT(1)   NOT NULL,
    data_source                   VARCHAR(4)   NOT NULL DEFAULT 'REAL',
    PRIMARY KEY (uei),
    CONSTRAINT fk_company_sam_company FOREIGN KEY (uei) REFERENCES company (uei),
    CONSTRAINT chk_sam_status CHECK (registration_status IN ('Active', 'Inactive')),
    CONSTRAINT chk_sam_small CHECK (small_for_primary_naics IN ('Y', 'N', 'E')),
    CONSTRAINT chk_sam_manufacturer CHECK (is_manufacturer IN (0, 1)),
    CONSTRAINT chk_sam_source CHECK (data_source = 'REAL')
);

-- Which NAICS codes each company is registered under (many-to-many).
-- Real rows from SAM.gov; mock rows for the mock shops.
CREATE TABLE company_naics (
    uei                 VARCHAR(12) NOT NULL,
    naics_code          VARCHAR(6)  NOT NULL,
    is_primary          TINYINT(1)  NOT NULL DEFAULT 0,
    sba_small_business  CHAR(1)     NULL,   -- Y, N, or E (meaning unconfirmed)
    data_source         VARCHAR(4)  NOT NULL,
    PRIMARY KEY (uei, naics_code),
    CONSTRAINT fk_company_naics_company FOREIGN KEY (uei) REFERENCES company (uei),
    CONSTRAINT fk_company_naics_naics FOREIGN KEY (naics_code) REFERENCES naics_code (naics_code),
    CONSTRAINT chk_company_naics_primary CHECK (is_primary IN (0, 1)),
    CONSTRAINT chk_company_naics_small CHECK (sba_small_business IN ('Y', 'N', 'E')),
    CONSTRAINT chk_company_naics_source CHECK (data_source IN ('REAL', 'MOCK'))
);

-- Certifications each mock shop holds, with validity dates. MOCK.
-- "Active" means expires_date >= the as-of date used by the queries.
CREATE TABLE company_certification (
    uei                 VARCHAR(12) NOT NULL,
    certification_code  VARCHAR(12) NOT NULL,
    issued_date         DATE        NOT NULL,
    expires_date        DATE        NOT NULL,
    data_source         VARCHAR(4)  NOT NULL DEFAULT 'MOCK',
    PRIMARY KEY (uei, certification_code),
    INDEX idx_company_cert_expires (certification_code, expires_date),
    CONSTRAINT fk_company_cert_company FOREIGN KEY (uei) REFERENCES company (uei),
    CONSTRAINT fk_company_cert_cert FOREIGN KEY (certification_code)
        REFERENCES certification (certification_code),
    CONSTRAINT chk_company_cert_dates CHECK (expires_date > issued_date),
    CONSTRAINT chk_company_cert_source CHECK (data_source = 'MOCK')
);

-- Capabilities each mock shop has, with limits. MOCK.
-- tolerance_in is NULL for finishing and inspection processes.
CREATE TABLE company_capability (
    uei               VARCHAR(12)  NOT NULL,
    capability_code   VARCHAR(12)  NOT NULL,
    max_part_size_in  DECIMAL(6,1) NOT NULL,
    tolerance_in      DECIMAL(6,4) NULL,
    data_source       VARCHAR(4)   NOT NULL DEFAULT 'MOCK',
    PRIMARY KEY (uei, capability_code),
    CONSTRAINT fk_company_cap_company FOREIGN KEY (uei) REFERENCES company (uei),
    CONSTRAINT fk_company_cap_capability FOREIGN KEY (capability_code)
        REFERENCES capability (capability_code),
    CONSTRAINT chk_company_cap_size CHECK (max_part_size_in > 0),
    CONSTRAINT chk_company_cap_tolerance CHECK (tolerance_in > 0),   -- NULL passes a CHECK
    CONSTRAINT chk_company_cap_source CHECK (data_source = 'MOCK')
);


-- =============================================================================
-- 3. Spending (real USAspending data, FY2022-FY2026, New England recipients)
-- =============================================================================

-- One row per contract or order. Descriptive details only.
-- WARNING: lifetime_obligated_amount covers the contract's whole life, including
-- years before FY2022. Never sum it for spending; use award_transaction.obligation.
-- record_origin = 'transactions_only' marks 4 awards rebuilt from their transactions.
CREATE TABLE contract_award (
    award_key                  VARCHAR(100)  NOT NULL,
    piid                       VARCHAR(50)   NOT NULL,
    parent_piid                VARCHAR(50)   NULL,
    recipient_uei              VARCHAR(12)   NULL,
    naics_code                 VARCHAR(6)    NOT NULL,
    psc_code                   VARCHAR(4)    NULL,
    agency_code                VARCHAR(4)    NULL,
    office_code                VARCHAR(6)    NULL,
    award_type                 VARCHAR(60)   NULL,
    base_action_date           DATE          NULL,
    latest_action_date         DATE          NULL,
    pop_start_date             DATE          NULL,
    pop_end_date               DATE          NULL,
    lifetime_obligated_amount  DECIMAL(15,2) NULL,
    potential_total_value      DECIMAL(15,2) NULL,
    description                TEXT          NULL,
    solicitation_id            VARCHAR(100)  NULL,
    extent_competed_code       VARCHAR(10)   NULL,
    extent_competed            VARCHAR(100)  NULL,
    type_of_set_aside_code     VARCHAR(20)   NULL,
    type_of_set_aside          VARCHAR(150)  NULL,
    number_of_offers_received  INT           NULL,
    record_origin              VARCHAR(20)   NOT NULL DEFAULT 'awards_file',
    data_source                VARCHAR(4)    NOT NULL DEFAULT 'REAL',
    PRIMARY KEY (award_key),
    CONSTRAINT fk_award_company FOREIGN KEY (recipient_uei) REFERENCES company (uei),
    CONSTRAINT fk_award_naics FOREIGN KEY (naics_code) REFERENCES naics_code (naics_code),
    CONSTRAINT fk_award_psc FOREIGN KEY (psc_code) REFERENCES psc (psc_code),
    CONSTRAINT fk_award_agency FOREIGN KEY (agency_code) REFERENCES agency (agency_code),
    CONSTRAINT fk_award_office FOREIGN KEY (office_code) REFERENCES contracting_office (office_code),
    CONSTRAINT chk_award_origin CHECK (record_origin IN ('awards_file', 'transactions_only')),
    CONSTRAINT chk_award_offers CHECK (number_of_offers_received >= 0),
    CONSTRAINT chk_award_source CHECK (data_source = 'REAL')
);

-- One row per contract action (the original award or a later modification).
-- ALL spending numbers come from here: SUM(obligation) grouped by fiscal_year.
-- Negative obligations are deobligations (money taken back) and are kept.
-- business_size is the contracting officer's call for this action, so it lives here.
CREATE TABLE award_transaction (
    transaction_key      VARCHAR(150)  NOT NULL,
    award_key            VARCHAR(100)  NOT NULL,
    modification_number  VARCHAR(30)   NULL,
    action_date          DATE          NOT NULL,
    fiscal_year          SMALLINT      NOT NULL,
    obligation           DECIMAL(15,2) NOT NULL,
    action_type          VARCHAR(100)  NULL,
    business_size        VARCHAR(40)   NULL,
    data_source          VARCHAR(4)    NOT NULL DEFAULT 'REAL',
    PRIMARY KEY (transaction_key),
    INDEX idx_transaction_fy (fiscal_year),
    CONSTRAINT fk_transaction_award FOREIGN KEY (award_key) REFERENCES contract_award (award_key),
    CONSTRAINT chk_transaction_fy CHECK (fiscal_year BETWEEN 2022 AND 2026),
    CONSTRAINT chk_transaction_source CHECK (data_source = 'REAL')
);

-- Subcontracts received by New England companies under DoD prime contracts.
-- prime_award_key is NOT a foreign key: most primes are outside New England, so only
-- 1,912 of 5,995 match a row in contract_award. Link to the prime company via prime_uei.
CREATE TABLE subaward (
    subaward_id       INT           NOT NULL,
    sam_report_id     VARCHAR(36)   NOT NULL,
    prime_award_key   VARCHAR(100)  NOT NULL,
    prime_piid        VARCHAR(50)   NOT NULL,
    prime_naics_code  VARCHAR(6)    NOT NULL,
    prime_uei         VARCHAR(12)   NOT NULL,
    subawardee_uei    VARCHAR(12)   NOT NULL,
    subaward_number   VARCHAR(60)   NULL,
    amount            DECIMAL(15,2) NOT NULL,
    action_date       DATE          NOT NULL,
    fiscal_year       SMALLINT      NOT NULL,
    description       TEXT          NULL,
    data_source       VARCHAR(4)    NOT NULL DEFAULT 'REAL',
    PRIMARY KEY (subaward_id),
    UNIQUE KEY uq_subaward_report (sam_report_id),
    CONSTRAINT fk_subaward_prime FOREIGN KEY (prime_uei) REFERENCES company (uei),
    CONSTRAINT fk_subaward_sub FOREIGN KEY (subawardee_uei) REFERENCES company (uei),
    CONSTRAINT fk_subaward_naics FOREIGN KEY (prime_naics_code) REFERENCES naics_code (naics_code),
    CONSTRAINT chk_subaward_fy CHECK (fiscal_year BETWEEN 2022 AND 2026),
    CONSTRAINT chk_subaward_source CHECK (data_source = 'REAL')
);


-- =============================================================================
-- 4. Matching (real SAM.gov opportunities + mock requirements and bids)
-- =============================================================================

-- DoD contract opportunities (solicitations) from SAM.gov, posted 2025-11-22 to 2026-11-21.
-- Not foreign keys: psc_code (many are 2-digit product groups) and office_code
-- (230 don't match contracting_office; some are names). office_name is kept for that reason.
-- agency_name from the CSV is deliberately left out (it is in agency; 3NF).
-- other_naics_codes is a list as delivered by SAM.gov (currently always empty).
CREATE TABLE opportunity (
    notice_id              VARCHAR(32)  NOT NULL,
    solicitation_number    VARCHAR(100) NOT NULL,
    title                  VARCHAR(255) NOT NULL,
    notice_type            VARCHAR(40)  NOT NULL,
    base_type              VARCHAR(40)  NOT NULL,
    is_biddable            TINYINT(1)   NOT NULL,
    is_open                TINYINT(1)   NOT NULL,
    naics_code             VARCHAR(6)   NOT NULL,
    other_naics_codes      VARCHAR(255) NULL,
    psc_code               VARCHAR(4)   NULL,
    agency_code            VARCHAR(4)   NOT NULL,
    office_code            VARCHAR(30)  NOT NULL,
    office_name            VARCHAR(80)  NOT NULL,
    office_state           VARCHAR(2)   NULL,
    office_zip             VARCHAR(10)  NULL,
    has_set_aside          TINYINT(1)   NOT NULL,
    set_aside_code         VARCHAR(10)  NULL,
    set_aside_description  VARCHAR(150) NULL,
    posted_date            DATE         NOT NULL,
    response_deadline_utc  DATETIME     NULL,
    archive_date           DATE         NULL,
    pop_city               VARCHAR(60)  NULL,
    pop_state              VARCHAR(3)   NULL,
    pop_zip                VARCHAR(10)  NULL,
    ui_link                VARCHAR(255) NOT NULL,
    data_source            VARCHAR(4)   NOT NULL DEFAULT 'REAL',
    PRIMARY KEY (notice_id),
    INDEX idx_opportunity_open (is_open, is_biddable),
    CONSTRAINT fk_opportunity_naics FOREIGN KEY (naics_code) REFERENCES naics_code (naics_code),
    CONSTRAINT fk_opportunity_agency FOREIGN KEY (agency_code) REFERENCES agency (agency_code),
    CONSTRAINT chk_opportunity_biddable CHECK (is_biddable IN (0, 1)),
    CONSTRAINT chk_opportunity_open CHECK (is_open IN (0, 1)),
    CONSTRAINT chk_opportunity_set_aside CHECK (has_set_aside IN (0, 1)),
    CONSTRAINT chk_opportunity_source CHECK (data_source = 'REAL')
);

-- Certifications an opportunity requires. MOCK (the public API has no such field).
CREATE TABLE opportunity_cert_requirement (
    notice_id           VARCHAR(32) NOT NULL,
    certification_code  VARCHAR(12) NOT NULL,
    data_source         VARCHAR(4)  NOT NULL DEFAULT 'MOCK',
    PRIMARY KEY (notice_id, certification_code),
    CONSTRAINT fk_opp_cert_opportunity FOREIGN KEY (notice_id) REFERENCES opportunity (notice_id),
    CONSTRAINT fk_opp_cert_cert FOREIGN KEY (certification_code)
        REFERENCES certification (certification_code),
    CONSTRAINT chk_opp_cert_source CHECK (data_source = 'MOCK')
);

-- Capabilities an opportunity requires. MOCK.
CREATE TABLE opportunity_capability_requirement (
    notice_id        VARCHAR(32) NOT NULL,
    capability_code  VARCHAR(12) NOT NULL,
    data_source      VARCHAR(4)  NOT NULL DEFAULT 'MOCK',
    PRIMARY KEY (notice_id, capability_code),
    CONSTRAINT fk_opp_cap_opportunity FOREIGN KEY (notice_id) REFERENCES opportunity (notice_id),
    CONSTRAINT fk_opp_cap_capability FOREIGN KEY (capability_code)
        REFERENCES capability (capability_code),
    CONSTRAINT chk_opp_cap_source CHECK (data_source = 'MOCK')
);

-- Mock ITAR flag for the 60 opportunities that have mock requirements.
-- Kept in its own table so real opportunity rows never carry a fake value.
CREATE TABLE opportunity_itar (
    notice_id           VARCHAR(32) NOT NULL,
    is_itar_controlled  TINYINT(1)  NOT NULL,
    data_source         VARCHAR(4)  NOT NULL DEFAULT 'MOCK',
    PRIMARY KEY (notice_id),
    CONSTRAINT fk_itar_opportunity FOREIGN KEY (notice_id) REFERENCES opportunity (notice_id),
    CONSTRAINT chk_itar_flag CHECK (is_itar_controlled IN (0, 1)),
    CONSTRAINT chk_itar_source CHECK (data_source = 'MOCK')
);

-- Bids (quotes) from mock shops on opportunities. MOCK.
-- A shop bids at most once per opportunity. The ITAR trigger (sql/procedures.sql)
-- checks the shop's ITAR registration against NEW.bid_date.
CREATE TABLE bid (
    bid_id       INT           NOT NULL AUTO_INCREMENT,
    notice_id    VARCHAR(32)   NOT NULL,
    uei          VARCHAR(12)   NOT NULL,
    bid_date     DATE          NOT NULL,
    bid_amount   DECIMAL(15,2) NOT NULL,
    outcome      VARCHAR(7)    NOT NULL DEFAULT 'pending',
    data_source  VARCHAR(4)    NOT NULL DEFAULT 'MOCK',
    PRIMARY KEY (bid_id),
    UNIQUE KEY uq_bid_shop_opportunity (notice_id, uei),
    CONSTRAINT fk_bid_opportunity FOREIGN KEY (notice_id) REFERENCES opportunity (notice_id),
    CONSTRAINT fk_bid_company FOREIGN KEY (uei) REFERENCES company (uei),
    CONSTRAINT chk_bid_amount CHECK (bid_amount > 0),
    CONSTRAINT chk_bid_outcome CHECK (outcome IN ('won', 'lost', 'pending')),
    CONSTRAINT chk_bid_source CHECK (data_source = 'MOCK')
);
