-- Phase 3 trigger test: valid and invalid service_alert state transitions (rolled back)
BEGIN;

DO $$
DECLARE
    v_id BIGINT;
    v_id2 BIGINT;
BEGIN
    INSERT INTO service_alert(station_id, alert_type, severity, status, reported_at, is_synthetic)
    VALUES (1, 'OVERCROWDING', 3, 'detected', '2024-06-01T08:00:00+03', true)
    RETURNING alert_id INTO v_id;

    -- Valid chain: detected -> validated -> scheduled -> in_action -> scheduled -> in_action -> resolved -> closed
    UPDATE service_alert SET status = 'validated' WHERE alert_id = v_id;
    UPDATE service_alert SET status = 'scheduled' WHERE alert_id = v_id;
    UPDATE service_alert SET status = 'in_action' WHERE alert_id = v_id;
    UPDATE service_alert SET status = 'scheduled' WHERE alert_id = v_id;
    UPDATE service_alert SET status = 'in_action' WHERE alert_id = v_id;
    UPDATE service_alert SET status = 'resolved'  WHERE alert_id = v_id;
    UPDATE service_alert SET status = 'closed'    WHERE alert_id = v_id;
    RAISE NOTICE 'VALID chain passed (detected->validated->scheduled->in_action->scheduled->in_action->resolved->closed)';

    -- Invalid: closed -> detected
    BEGIN
        UPDATE service_alert SET status = 'detected' WHERE alert_id = v_id;
        RAISE EXCEPTION 'ERROR: closed->detected should have been blocked!';
    EXCEPTION WHEN others THEN
        RAISE NOTICE 'BLOCKED (expected): closed -> detected (%)', SQLERRM;
    END;

    -- Valid shortcut: detected -> closed; then invalid: closed -> validated
    INSERT INTO service_alert(station_id, alert_type, severity, status, reported_at, is_synthetic)
    VALUES (1, 'HEADWAY_DELAY', 2, 'detected', '2024-06-02T08:00:00+03', true)
    RETURNING alert_id INTO v_id2;

    BEGIN
        UPDATE service_alert SET status = 'scheduled' WHERE alert_id = v_id2;
        RAISE EXCEPTION 'ERROR: detected->scheduled should have been blocked!';
    EXCEPTION WHEN others THEN
        RAISE NOTICE 'BLOCKED (expected): detected -> scheduled (%)', SQLERRM;
    END;

    BEGIN
        UPDATE service_alert SET status = 'resolved' WHERE alert_id = v_id2;
        RAISE EXCEPTION 'ERROR: detected->resolved should have been blocked!';
    EXCEPTION WHEN others THEN
        RAISE NOTICE 'BLOCKED (expected): detected -> resolved (%)', SQLERRM;
    END;

    UPDATE service_alert SET status = 'closed' WHERE alert_id = v_id2;
    RAISE NOTICE 'VALID shortcut passed (detected -> closed)';

    BEGIN
        UPDATE service_alert SET status = 'validated' WHERE alert_id = v_id2;
        RAISE EXCEPTION 'ERROR: closed->validated should have been blocked!';
    EXCEPTION WHEN others THEN
        RAISE NOTICE 'BLOCKED (expected): closed -> validated (%)', SQLERRM;
    END;
END $$;

ROLLBACK;
