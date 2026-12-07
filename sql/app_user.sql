-- Limited MySQL user for the Streamlit web app (app/).
-- It can read data, call match_shops and insert bids. It cannot UPDATE,
-- DELETE, DROP or change the schema. The ITAR trigger and match_shops still
-- work: they run with their definer's privileges.
--
-- Run once as root, after replacing CHANGE_ME with a real password:
--   mysql -u root -p < sql/app_user.sql
-- Never commit the real password. Put it in .env as APP_DB_PASSWORD.
CREATE USER IF NOT EXISTS 'dsdb_web'@'localhost' IDENTIFIED BY 'CHANGE_ME';
GRANT SELECT ON defense_supplier_db.* TO 'dsdb_web'@'localhost';
GRANT INSERT ON defense_supplier_db.bid TO 'dsdb_web'@'localhost';
GRANT EXECUTE ON PROCEDURE defense_supplier_db.match_shops TO 'dsdb_web'@'localhost';
FLUSH PRIVILEGES;
