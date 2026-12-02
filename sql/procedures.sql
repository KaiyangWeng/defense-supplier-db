-- =============================================================================
-- Stored programs: procedures, functions, triggers
-- CS3200 Group 17, MySQL 8.0+. Run after sql/schema.sql and etl/load.py.
--
-- DELIMITER switches the statement terminator to $$ so the semicolons inside
-- a procedure body don't end the CREATE PROCEDURE statement early.
-- Works in the mysql command-line client and in MySQL Workbench.
-- =============================================================================

USE defense_supplier_db;


-- =============================================================================
-- match_shops(notice_id, as_of_date)                                  issue #22
-- =============================================================================
-- Question it answers:
--   "For one opportunity, which Massachusetts shops are fully qualified,
--    and in what order should we recommend them?"
--
-- Step 1, qualify (relational division): a shop qualifies only if there is
--   NO required certification it lacks an unexpired copy of, and NO required
--   capability it lacks. This is the "NOT EXISTS ... NOT EXISTS" pattern.
--
-- Step 2, score each qualified shop out of 100:
--   40  NAICS match:   the shop is registered under the opportunity's NAICS code
--   40  Past performance: 40 x win rate on decided (won/lost) bids placed before
--                      as_of_date; 0 for shops with no decided bids
--   20  Certification headroom: every required certification is still valid
--                      at least 90 days after as_of_date (no renewal risk)
--   Ties are broken by company name.
--
-- Parameters:
--   p_notice_id   opportunity.notice_id (VARCHAR(32); the proposal's INT key was
--                 replaced because notice_id is SAM.gov's real identifier)
--   p_as_of_date  the date certifications must be valid on. NULL means today.
--                 Demo with '2026-11-21' (the mock data snapshot date) so results
--                 don't change as certifications expire in real time.
--
-- Errors (SQLSTATE 45000): unknown notice_id, or an opportunity with no
--   requirements on file (otherwise every shop would "qualify" vacuously).
--
-- Example:
--   CALL match_shops('29c6ec2028234821abc9492aab9caa1f', '2026-11-21');
-- =============================================================================

DROP PROCEDURE IF EXISTS match_shops;

DELIMITER $$

CREATE PROCEDURE match_shops(
    IN p_notice_id  VARCHAR(32),
    IN p_as_of_date DATE
)
BEGIN
    DECLARE v_as_of DATE DEFAULT COALESCE(p_as_of_date, CURDATE());

    -- Guard 1: the opportunity must exist.
    IF NOT EXISTS (SELECT 1 FROM opportunity WHERE notice_id = p_notice_id) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'match_shops: no opportunity with this notice_id';
    END IF;

    -- Guard 2: it must have at least one requirement on file.
    IF NOT EXISTS (SELECT 1 FROM opportunity_cert_requirement WHERE notice_id = p_notice_id)
       AND NOT EXISTS (SELECT 1 FROM opportunity_capability_requirement WHERE notice_id = p_notice_id) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'match_shops: this opportunity has no requirements on file';
    END IF;

    WITH qualified AS (
        -- Step 1: relational division. Massachusetts shops with no missing requirement.
        SELECT c.uei,
               c.company_name,
               c.city
        FROM company AS c
        WHERE c.state_code = 'MA'
          -- no required certification the shop lacks (unexpired on v_as_of)
          AND NOT EXISTS (
                SELECT 1
                FROM opportunity_cert_requirement AS r
                WHERE r.notice_id = p_notice_id
                  AND NOT EXISTS (
                        SELECT 1
                        FROM company_certification AS cc
                        WHERE cc.uei = c.uei
                          AND cc.certification_code = r.certification_code
                          AND cc.issued_date <= v_as_of
                          AND cc.expires_date >= v_as_of))
          -- no required capability the shop lacks
          AND NOT EXISTS (
                SELECT 1
                FROM opportunity_capability_requirement AS r
                WHERE r.notice_id = p_notice_id
                  AND NOT EXISTS (
                        SELECT 1
                        FROM company_capability AS cap
                        WHERE cap.uei = c.uei
                          AND cap.capability_code = r.capability_code))
    ),
    factors AS (
        -- Step 2: the three scoring factors for each qualified shop.
        SELECT q.uei,
               q.company_name,
               q.city,
               -- NAICS match
               EXISTS (
                   SELECT 1
                   FROM company_naics AS cn
                   JOIN opportunity AS o ON o.naics_code = cn.naics_code
                   WHERE o.notice_id = p_notice_id
                     AND cn.uei = q.uei) AS naics_match,
               -- past performance: decided bids before the as-of date
               (SELECT COUNT(*)
                FROM bid AS b
                WHERE b.uei = q.uei
                  AND b.outcome IN ('won', 'lost')
                  AND b.bid_date < v_as_of) AS decided_bids,
               (SELECT COUNT(*)
                FROM bid AS b
                WHERE b.uei = q.uei
                  AND b.outcome = 'won'
                  AND b.bid_date < v_as_of) AS won_bids,
               -- earliest expiry among the shop's required certifications
               (SELECT MIN(cc.expires_date)
                FROM opportunity_cert_requirement AS r
                JOIN company_certification AS cc
                  ON cc.certification_code = r.certification_code
                 AND cc.uei = q.uei
                WHERE r.notice_id = p_notice_id) AS earliest_cert_expiry
        FROM qualified AS q
    ),
    scored AS (
        SELECT f.*,
               40 * f.naics_match AS naics_points,
               ROUND(40 * IF(f.decided_bids = 0, 0, f.won_bids / f.decided_bids), 1) AS performance_points,
               -- no required certifications at all also means no renewal risk
               IF(f.earliest_cert_expiry IS NULL
                  OR f.earliest_cert_expiry >= DATE_ADD(v_as_of, INTERVAL 90 DAY), 20, 0) AS headroom_points
        FROM factors AS f
    )
    SELECT RANK() OVER (ORDER BY naics_points + performance_points + headroom_points DESC) AS match_rank,
           uei,
           company_name,
           city,
           naics_points,
           performance_points,
           headroom_points,
           naics_points + performance_points + headroom_points AS match_score,
           decided_bids,
           won_bids,
           earliest_cert_expiry
    FROM scored
    ORDER BY match_score DESC,
             company_name;
END$$

DELIMITER ;



-- =============================================================================
-- trg_enforce_itar_compliance                                         issue #23
-- =============================================================================
-- Purpose:
--   "Reject a bid on an ITAR-controlled opportunity unless the shop holds a 
--    valid ITAR registration on the bid date."
--
-- Check if the opportunity is ITAR-controlled:
--   opportunity_itar.is_itar_controlled = 1
--
-- If the opportunity is ITAR-controlled, the shop must hold a valid ITAR 
-- registration on the bid date:  
--   certification_code = 'ITAR_REG' AND issued_date <= NEW.bid_date AND 
--   expires_date >= NEW.bid_date
--
-- The trigger checks ITAR validity on NEW.bid_date, not CURDATE(). If the 
--   trigger compares against current date, a shop whose ITAR registration was 
--   valid when it bid, but has since expired, would be wrongly rejected.
--
-- Error (SQLSTATE 45000): controlled opportunity and no valid ITAR registration.
-- =============================================================================

DROP TRIGGER IF EXISTS trg_enforce_itar_compliance;

DELIMITER $$

CREATE TRIGGER trg_enforce_itar_compliance
	BEFORE INSERT ON bid
	FOR EACH ROW
BEGIN
    DECLARE v_itar_controlled TINYINT DEFAULT 0;
    DECLARE v_valid_reg INT DEFAULT 0;

    -- is the opportunity ITAR-controlled? (no row leaves default of 0)
    SELECT is_itar_controlled
    INTO v_itar_controlled
    FROM opportunity_itar
    WHERE notice_id = NEW.notice_id
    LIMIT 1;
    
    -- if ITAR-controlled, did the shop hold a valid ITAR registration on bid date?
    IF v_itar_controlled = 1 THEN
        SELECT COUNT(*)
        INTO v_valid_reg
        FROM company_certification
        WHERE uei = NEW.uei
          AND certification_code = 'ITAR_REG'
          AND issued_date <= NEW.bid_date
          AND expires_date >= NEW.bid_date;
		    -- reject bid if the shop had no valid ITAR registration on bid date
        IF v_valid_reg = 0 THEN
            SIGNAL SQLSTATE '45000'
                SET MESSAGE_TEXT = 'ITAR violation: shop had no valid ITAR registration on bid date';
        END IF;
    END IF;
END$$

DELIMITER ;
