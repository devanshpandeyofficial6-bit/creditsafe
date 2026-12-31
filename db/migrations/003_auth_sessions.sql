-- Repeatable migration 003: password-based login (argon2), expiring sessions, logout, and lockout.
-- The `api` role has NO direct SELECT/INSERT/UPDATE/DELETE on auth_credentials or auth_sessions;
-- access is granted only through narrow SECURITY DEFINER functions with fixed search_path.

CREATE TABLE IF NOT EXISTS public.auth_credentials (
  user_id integer PRIMARY KEY REFERENCES public.users(id) ON DELETE CASCADE,
  username text NOT NULL UNIQUE,
  password_hash text NOT NULL,
  failed_attempts integer NOT NULL DEFAULT 0,
  locked_until timestamptz NULL
);

CREATE TABLE IF NOT EXISTS public.auth_sessions (
  token_hash text PRIMARY KEY,
  user_id integer NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz NULL
);

REVOKE ALL ON TABLE public.auth_credentials FROM PUBLIC, api;
REVOKE ALL ON TABLE public.auth_sessions FROM PUBLIC, api;

CREATE OR REPLACE FUNCTION public.get_login_record(p_username text)
RETURNS TABLE(user_id integer, role text, password_hash text, failed_attempts integer, locked_until timestamptz)
LANGUAGE sql
SECURITY DEFINER
STABLE
SET search_path = pg_catalog, public
AS $$
  SELECT c.user_id, u.role, c.password_hash, c.failed_attempts, c.locked_until
  FROM public.auth_credentials c
  JOIN public.users u ON u.id = c.user_id
  WHERE c.username = p_username;
$$;

CREATE OR REPLACE FUNCTION public.record_login_failure(
  p_username text,
  p_max_attempts integer,
  p_lock_seconds integer
)
RETURNS TABLE(failed_attempts integer, locked_until timestamptz)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
  RETURN QUERY
  UPDATE public.auth_credentials c
  SET
    failed_attempts = CASE
      WHEN c.locked_until IS NOT NULL AND c.locked_until <= now() THEN 1
      ELSE c.failed_attempts + 1
    END,
    locked_until = CASE
      WHEN (CASE WHEN c.locked_until IS NOT NULL AND c.locked_until <= now() THEN 1 ELSE c.failed_attempts + 1 END) >= p_max_attempts
        THEN now() + make_interval(secs => p_lock_seconds)
      ELSE NULL
    END
  WHERE c.username = p_username
  RETURNING c.failed_attempts, c.locked_until;
END;
$$;

CREATE OR REPLACE FUNCTION public.record_login_success(p_username text)
RETURNS void
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
  UPDATE public.auth_credentials
  SET failed_attempts = 0, locked_until = NULL
  WHERE username = p_username;
$$;

CREATE OR REPLACE FUNCTION public.create_auth_session(
  p_user_id integer,
  p_token_hash text,
  p_ttl_seconds integer
)
RETURNS timestamptz
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
  INSERT INTO public.auth_sessions(token_hash, user_id, expires_at)
  VALUES (p_token_hash, p_user_id, now() + make_interval(secs => p_ttl_seconds))
  RETURNING expires_at;
$$;

CREATE OR REPLACE FUNCTION public.lookup_auth_session(p_token_hash text)
RETURNS TABLE(user_id integer, role text)
LANGUAGE sql
SECURITY DEFINER
STABLE
SET search_path = pg_catalog, public
AS $$
  SELECT s.user_id, u.role
  FROM public.auth_sessions s
  JOIN public.users u ON u.id = s.user_id
  WHERE s.token_hash = p_token_hash
    AND s.revoked_at IS NULL
    AND s.expires_at > now();
$$;

CREATE OR REPLACE FUNCTION public.revoke_auth_session(p_token_hash text)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
  v_count integer;
BEGIN
  UPDATE public.auth_sessions
  SET revoked_at = now()
  WHERE token_hash = p_token_hash AND revoked_at IS NULL;
  GET DIAGNOSTICS v_count = ROW_COUNT;
  RETURN v_count > 0;
END;
$$;

REVOKE ALL ON FUNCTION public.get_login_record(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.record_login_failure(text, integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.record_login_success(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.create_auth_session(integer, text, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.lookup_auth_session(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.revoke_auth_session(text) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION public.get_login_record(text) TO api;
GRANT EXECUTE ON FUNCTION public.record_login_failure(text, integer, integer) TO api;
GRANT EXECUTE ON FUNCTION public.record_login_success(text) TO api;
GRANT EXECUTE ON FUNCTION public.create_auth_session(integer, text, integer) TO api;
GRANT EXECUTE ON FUNCTION public.lookup_auth_session(text) TO api;
GRANT EXECUTE ON FUNCTION public.revoke_auth_session(text) TO api;
