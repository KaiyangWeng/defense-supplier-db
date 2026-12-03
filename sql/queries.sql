USE defense_supplier_db;

-- =============================================================================
-- 7.1 Relational division:
-- For an open solicitation, which Massachusetts shops hold EVERY required
-- certification (unexpired on the 2026-11-21 snapshot date) AND EVERY required
-- capability?
--
-- "Holds every requirement" is written as a double negative:
--   there is NO requirement for which the shop has NO matching record.
-- Shops are the mock Massachusetts shops (data_source = 'MOCK'); real companies
-- have no certification or capability records. Requirements are mock data on a
-- real SAM.gov opportunity. Expiry is checked against a fixed as-of date (not
-- CURDATE()) so the output is the same on any day.
-- =============================================================================
SET @as_of_date = '2026-11-21';
SET @notice_id  = '7ebfd2ba70d14e6999b69d6d73bf1520';  -- "Valve Assembly", NAICS 336412

SELECT
    c.uei,
    c.company_name,
    c.city
FROM opportunity AS o
CROSS JOIN company AS c
WHERE o.notice_id = @notice_id
  AND o.is_open = 1
  AND c.state_code = 'MA'
  AND c.data_source = 'MOCK'
  -- No required certification is missing (or expired) for this shop
  AND NOT EXISTS (
        SELECT 1
        FROM opportunity_cert_requirement AS ocr
        WHERE ocr.notice_id = o.notice_id
          AND NOT EXISTS (
                SELECT 1
                FROM company_certification AS cc
                WHERE cc.uei = c.uei
                  AND cc.certification_code = ocr.certification_code
                  AND cc.expires_date >= @as_of_date
          )
  )
  -- No required capability is missing for this shop
  AND NOT EXISTS (
        SELECT 1
        FROM opportunity_capability_requirement AS ocap
        WHERE ocap.notice_id = o.notice_id
          AND NOT EXISTS (
                SELECT 1
                FROM company_capability AS cp
                WHERE cp.uei = c.uei
                  AND cp.capability_code = ocap.capability_code
          )
  )
ORDER BY c.company_name;

-- =============================================================================
-- 7.2 Spending breakdown:
-- How much did DoD obligate in each of our 5 NAICS codes over FY2022-2026,
-- and what share went to small businesses vs. other-than-small businesses?
--
-- Spending = SUM(award_transaction.obligation), net of deobligations; we never
-- use lifetime_obligated_amount. Business size is the contracting officer's
-- determination recorded on each transaction. All contracts are included
-- (products and services), matching query 7.4 and docs/DATA_CLEANING.md.
-- =============================================================================
SELECT
    ca.naics_code,
    n.title,
    SUM(t.obligation) AS total_obligation,
    SUM(CASE WHEN t.business_size = 'SMALL BUSINESS' THEN t.obligation ELSE 0 END) AS small_business,
    SUM(CASE WHEN t.business_size <> 'SMALL BUSINESS' THEN t.obligation ELSE 0 END) AS other_than_small,
    ROUND(100 * SUM(CASE WHEN t.business_size = 'SMALL BUSINESS' THEN t.obligation ELSE 0 END)
          / SUM(t.obligation), 1) AS small_business_pct
FROM award_transaction AS t
JOIN contract_award AS ca ON ca.award_key = t.award_key
JOIN naics_code AS n ON n.naics_code = ca.naics_code
WHERE t.fiscal_year BETWEEN 2022 AND 2026
GROUP BY ca.naics_code, n.title
ORDER BY total_obligation DESC;




-- =============================================================================
-- 7.3 Correlated subquery:
-- Which suppliers have an average award value above the average award value
-- for their NAICS code?
--
-- Award value = the award's net FY2022-2026 obligations: SUM(obligation) over
-- its transactions. We never use lifetime_obligated_amount (lifetime value).
-- NAICS used: the contract's own naics_code (contract_award.naics_code), not the
-- company's primary NAICS, so each award is compared with awards of its own code.
-- Deobligations (negative amounts) are kept: they reduce the award's net total,
-- because the money was really taken back.
-- The correlated subquery in HAVING looks up the average for the outer row's
-- naics_code, so it is evaluated per supplier group.
-- =============================================================================
WITH award_totals AS (
    -- one row per award: its net FY2022-2026 obligations
    SELECT
        ca.award_key,
        ca.recipient_uei,
        ca.naics_code,
        SUM(t.obligation) AS award_total
    FROM contract_award AS ca
    JOIN award_transaction AS t
        ON t.award_key = ca.award_key
    WHERE t.fiscal_year BETWEEN 2022 AND 2026
    GROUP BY ca.award_key, ca.recipient_uei, ca.naics_code
),
naics_avg AS (
    -- one row per NAICS code: the average award value
    SELECT
        naics_code,
        AVG(award_total) AS avg_award
    FROM award_totals
    GROUP BY naics_code
)
SELECT
    a.naics_code,
    c.company_name,
    c.state_code,
    COUNT(*)                     AS awards,
    ROUND(AVG(a.award_total), 0) AS supplier_avg_award,
    ROUND((SELECT n.avg_award
           FROM naics_avg AS n
           WHERE n.naics_code = a.naics_code), 0) AS naics_avg_award
FROM award_totals AS a
JOIN company AS c
    ON c.uei = a.recipient_uei
GROUP BY a.naics_code, a.recipient_uei, c.company_name, c.state_code
HAVING AVG(a.award_total) > (
    SELECT n.avg_award
    FROM naics_avg AS n
    WHERE n.naics_code = a.naics_code    -- correlated: uses the outer row's NAICS
)
ORDER BY a.naics_code, supplier_avg_award DESC;
-- ===================================================================================

-- 7.4
-- Calculates Codes with disproportionate contribution from top 3 awards
-- Returns Naics codes with top 3 representing more than 50% of transaction award amount
-- ======================================================================================
WITH recipient_totals AS (
    SELECT
        contract_award.naics_code,
        contract_award.recipient_uei,
        SUM(award_transaction.obligation) AS total
    FROM award_transaction
    JOIN contract_award ON contract_award.award_key = award_transaction.award_key
    WHERE contract_award.recipient_uei IS NOT NULL            -- recipient_uei is nullable
    GROUP BY contract_award.naics_code, contract_award.recipient_uei
    HAVING SUM(award_transaction.obligation) > 0                  -- positive net totals only
),
ranked AS (
    SELECT
        naics_code,
        recipient_uei,
        total,
        RANK() OVER (PARTITION BY naics_code ORDER BY total DESC) AS rnk,
        SUM(total) OVER (PARTITION BY naics_code)                 AS naics_total
    FROM recipient_totals
)
SELECT
    naics_code.naics_code AS "Naics Code",
    naics_code.title AS "Title",
    COUNT(*) AS "Number Of Award Recipients",
    SUM(CASE WHEN r.rnk <= 3 THEN r.total END) AS `Top 3 Total`,
    MAX(r.naics_total) AS "Total Awarded",
    ROUND(100 * SUM(CASE WHEN r.rnk <= 3 THEN r.total END) / MAX(r.naics_total), 1)
    AS "Top 3 Percentage Share"
FROM ranked AS r
JOIN naics_code ON naics_code.naics_code = r.naics_code
GROUP BY r.naics_code, naics_code.title
HAVING SUM(CASE WHEN r.rnk <= 3 THEN r.total END) > 0.5 * MAX(r.naics_total)
ORDER BY `Top 3 Total` DESC;   -- backticks name the column; "double quotes" would be a string constant

-- =============================================================================
-- 7.5 Capability gaps:
-- (a) Which open opportunities can NO Massachusetts shop fulfill?
-- (b) Which requirement (certification or capability) blocks them most often?
--
-- A "gap" is one (opportunity, shop, requirement) the shop does not meet:
-- a missing or expired certification (checked on 2026-11-21), or a missing
-- capability. An opportunity has zero qualified shops when EVERY shop has at
-- least one gap on it. Shops are the mock MA shops (data_source = 'MOCK');
-- requirements are mock data on real open SAM.gov opportunities.
-- In (b), "blocks most often" = how many times the requirement is a shop's ONLY
-- gap on a zero-match opportunity (the shop would qualify with just that one).
-- =============================================================================
SET @as_of_date = '2026-11-21';

-- 7.5a: open opportunities with zero qualified shops
WITH requirement AS (
    -- certification and capability requirements in one list
    SELECT notice_id, 'certification' AS req_type, certification_code AS req_code
    FROM opportunity_cert_requirement
    UNION ALL
    SELECT notice_id, 'capability', capability_code
    FROM opportunity_capability_requirement
),
shop AS (
    SELECT uei
    FROM company
    WHERE state_code = 'MA'
      AND data_source = 'MOCK'
),
gap AS (
    -- one row per (open opportunity, shop, requirement the shop does NOT meet)
    SELECT r.notice_id, s.uei, r.req_type, r.req_code
    FROM requirement AS r
    JOIN opportunity AS o
        ON o.notice_id = r.notice_id
       AND o.is_open = 1
    CROSS JOIN shop AS s
    WHERE (r.req_type = 'certification'
           AND NOT EXISTS (
                SELECT 1
                FROM company_certification AS cc
                WHERE cc.uei = s.uei
                  AND cc.certification_code = r.req_code
                  AND cc.expires_date >= @as_of_date))
       OR (r.req_type = 'capability'
           AND NOT EXISTS (
                SELECT 1
                FROM company_capability AS cp
                WHERE cp.uei = s.uei
                  AND cp.capability_code = r.req_code))
),
zero_match AS (
    -- every shop has at least one gap on these opportunities
    SELECT notice_id
    FROM gap
    GROUP BY notice_id
    HAVING COUNT(DISTINCT uei) = (SELECT COUNT(*) FROM shop)
),
shop_gap_count AS (
    SELECT notice_id, uei, COUNT(*) AS n_missing
    FROM gap
    GROUP BY notice_id, uei
)
SELECT
    o.notice_id,
    o.title,
    o.naics_code,
    (SELECT COUNT(*) FROM requirement AS r WHERE r.notice_id = o.notice_id) AS requirements,
    (SELECT MIN(n_missing) FROM shop_gap_count AS g WHERE g.notice_id = o.notice_id) AS closest_shop_missing
FROM zero_match AS z
JOIN opportunity AS o
    ON o.notice_id = z.notice_id
ORDER BY closest_shop_missing, o.naics_code, o.title;

-- 7.5b: which requirement blocks the zero-match opportunities most often
WITH requirement AS (
    SELECT notice_id, 'certification' AS req_type, certification_code AS req_code
    FROM opportunity_cert_requirement
    UNION ALL
    SELECT notice_id, 'capability', capability_code
    FROM opportunity_capability_requirement
),
shop AS (
    SELECT uei
    FROM company
    WHERE state_code = 'MA'
      AND data_source = 'MOCK'
),
gap AS (
    SELECT r.notice_id, s.uei, r.req_type, r.req_code
    FROM requirement AS r
    JOIN opportunity AS o
        ON o.notice_id = r.notice_id
       AND o.is_open = 1
    CROSS JOIN shop AS s
    WHERE (r.req_type = 'certification'
           AND NOT EXISTS (
                SELECT 1
                FROM company_certification AS cc
                WHERE cc.uei = s.uei
                  AND cc.certification_code = r.req_code
                  AND cc.expires_date >= @as_of_date))
       OR (r.req_type = 'capability'
           AND NOT EXISTS (
                SELECT 1
                FROM company_capability AS cp
                WHERE cp.uei = s.uei
                  AND cp.capability_code = r.req_code))
),
zero_match AS (
    SELECT notice_id
    FROM gap
    GROUP BY notice_id
    HAVING COUNT(DISTINCT uei) = (SELECT COUNT(*) FROM shop)
),
sole_gap AS (
    -- (opportunity, shop) pairs where the shop misses exactly one requirement
    SELECT notice_id, uei
    FROM gap
    GROUP BY notice_id, uei
    HAVING COUNT(*) = 1
)
SELECT
    g.req_type,
    g.req_code,
    SUM(sg.uei IS NOT NULL)     AS times_only_missing_item,
    COUNT(DISTINCT g.notice_id) AS zero_match_opps_requiring_it,
    COUNT(*)                    AS shop_opportunity_pairs_failed
FROM gap AS g
JOIN zero_match AS z
    ON z.notice_id = g.notice_id
LEFT JOIN sole_gap AS sg
    ON sg.notice_id = g.notice_id
   AND sg.uei = g.uei
GROUP BY g.req_type, g.req_code
ORDER BY times_only_missing_item DESC, shop_opportunity_pairs_failed DESC;

-- =============================================================================
-- 7.6 Match ranking (window function):
-- For every open opportunity, which qualified Massachusetts shops are the
-- best fit, ranked by match score? Show the top 3 shops per opportunity.
--
-- Uses the same 100-point score as the match_shops procedure, but for all
-- open opportunities at once instead of one notice_id:
--   40  NAICS match:      the shop is registered under the opportunity's NAICS
--   40  Past performance: 40 x win rate on decided (won/lost) bids placed
--                         before the as-of date; 0 if no decided bids
--   20  Cert headroom:    every required certification is still valid at
--                         least 90 days after the as-of date
-- RANK() OVER (PARTITION BY notice_id ...) restarts the ranking for each
-- opportunity; tied shops share a rank.
--
-- Shops, certifications, capabilities, requirements and bids are MOCK data;
-- opportunity titles and NAICS codes are real (SAM.gov).
-- =============================================================================
SET @as_of_date = '2026-11-21';   -- mock data snapshot date

WITH open_opp AS (
    -- open opportunities that have at least one requirement on file
    SELECT o.notice_id, o.title, o.naics_code
    FROM opportunity AS o
    WHERE o.is_open = 1
      AND (EXISTS (SELECT 1 FROM opportunity_cert_requirement AS r
                   WHERE r.notice_id = o.notice_id)
           OR EXISTS (SELECT 1 FROM opportunity_capability_requirement AS r
                      WHERE r.notice_id = o.notice_id))
),
qualified AS (
    -- relational division: shops missing no certification and no capability
    SELECT oo.notice_id, oo.title, oo.naics_code,
           c.uei, c.company_name
    FROM open_opp AS oo
    CROSS JOIN company AS c
    WHERE c.state_code = 'MA'
      AND c.data_source = 'MOCK'
      AND NOT EXISTS (
            SELECT 1
            FROM opportunity_cert_requirement AS r
            WHERE r.notice_id = oo.notice_id
              AND NOT EXISTS (
                    SELECT 1
                    FROM company_certification AS cc
                    WHERE cc.uei = c.uei
                      AND cc.certification_code = r.certification_code
                      AND cc.issued_date <= @as_of_date
                      AND cc.expires_date >= @as_of_date))
      AND NOT EXISTS (
            SELECT 1
            FROM opportunity_capability_requirement AS r
            WHERE r.notice_id = oo.notice_id
              AND NOT EXISTS (
                    SELECT 1
                    FROM company_capability AS cp
                    WHERE cp.uei = c.uei
                      AND cp.capability_code = r.capability_code))
),
bid_record AS (
    -- each shop's decided bids before the as-of date
    SELECT b.uei,
           COUNT(*)                AS decided_bids,
           SUM(b.outcome = 'won')  AS won_bids
    FROM bid AS b
    WHERE b.outcome IN ('won', 'lost')
      AND b.bid_date < @as_of_date
    GROUP BY b.uei
),
scored AS (
    SELECT q.notice_id, q.title, q.naics_code, q.uei, q.company_name,
           -- 40: NAICS match
           40 * EXISTS (SELECT 1
                        FROM company_naics AS cn
                        WHERE cn.uei = q.uei
                          AND cn.naics_code = q.naics_code) AS naics_points,
           -- 40: win rate
           ROUND(40 * COALESCE(br.won_bids / br.decided_bids, 0), 1) AS performance_points,
           -- 20: earliest required cert expires 90+ days out (or none required)
           IF(COALESCE((SELECT MIN(cc.expires_date)
                        FROM opportunity_cert_requirement AS r
                        JOIN company_certification AS cc
                          ON cc.certification_code = r.certification_code
                         AND cc.uei = q.uei
                        WHERE r.notice_id = q.notice_id),
                       '9999-12-31') >= DATE_ADD(@as_of_date, INTERVAL 90 DAY),
              20, 0) AS headroom_points
    FROM qualified AS q
    LEFT JOIN bid_record AS br
        ON br.uei = q.uei
),
ranked AS (
    SELECT s.*,
           naics_points + performance_points + headroom_points AS match_score,
           RANK() OVER (PARTITION BY s.notice_id
                        ORDER BY naics_points + performance_points + headroom_points DESC)
               AS match_rank,
           COUNT(*) OVER (PARTITION BY s.notice_id) AS qualified_shops
    FROM scored AS s
)
SELECT notice_id,
       LEFT(title, 40) AS title,
       naics_code,
       qualified_shops,
       match_rank,
       company_name,
       naics_points,
       performance_points,
       headroom_points,
       match_score
FROM ranked
WHERE match_rank <= 3
ORDER BY qualified_shops DESC, notice_id, match_rank, company_name;
