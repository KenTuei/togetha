"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { ApiError, apiRequest, authorizedRequest } from "@/lib/api";
import type { TokenResponse, User } from "@/lib/types";

type AuthContextValue = {
  user: User | null;
  ready: boolean;
  authError: string | null;
  signIn: (email: string, password: string) => Promise<void>;
  register: (displayName: string, email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  request: <T>(path: string, init?: RequestInit) => Promise<T>;
};

const AuthContext = createContext<AuthContextValue | null>(null);
const REFRESH_KEY = "togetha-refresh-token";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const refreshPromiseRef = useRef<Promise<string> | null>(null);
  const restorationPromiseRef = useRef<Promise<void> | null>(null);
  const sessionGenerationRef = useRef(0);

  const storeSession = useCallback((tokens: TokenResponse, generation?: number) => {
    if (
      generation !== undefined &&
      sessionGenerationRef.current !== generation
    ) {
      return null;
    }
    window.sessionStorage.setItem(REFRESH_KEY, tokens.refresh_token);
    setAccessToken(tokens.access_token);
    return tokens.access_token;
  }, []);

  const clearSession = useCallback(() => {
    window.sessionStorage.removeItem(REFRESH_KEY);
    setAccessToken(null);
    setUser(null);
  }, []);

  const renewSession = useCallback(() => {
    if (refreshPromiseRef.current) {
      return refreshPromiseRef.current;
    }

    const generation = sessionGenerationRef.current;
    const operation = (async () => {
      const refreshToken = window.sessionStorage.getItem(REFRESH_KEY);
      if (!refreshToken) {
        if (sessionGenerationRef.current === generation) {
          clearSession();
        }
        throw new Error("Your session has ended. Please sign in again.");
      }

      try {
        const tokens = await apiRequest<TokenResponse>("/auth/refresh", {
          method: "POST",
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
        if (sessionGenerationRef.current !== generation) {
          throw new Error("Your session has ended. Please sign in again.");
        }
        const token = storeSession(tokens, generation);
        if (!token) {
          throw new Error("Your session has ended. Please sign in again.");
        }
        return token;
      } catch (error) {
        if (
          sessionGenerationRef.current === generation &&
          error instanceof ApiError &&
          error.status === 401
        ) {
          clearSession();
        }
        throw error;
      }
    })();

    const trackedOperation = operation.then(
      (token) => {
        if (refreshPromiseRef.current === trackedOperation) {
          refreshPromiseRef.current = null;
        }
        return token;
      },
      (error) => {
        if (refreshPromiseRef.current === trackedOperation) {
          refreshPromiseRef.current = null;
        }
        throw error;
      },
    );

    refreshPromiseRef.current = trackedOperation;
    return trackedOperation;
  }, [clearSession, storeSession]);

  const fetchProfile = useCallback(async (token: string, generation?: number) => {
    const profile = await authorizedRequest<User>("/auth/me", token);
    if (
      generation === undefined ||
      sessionGenerationRef.current === generation
    ) {
      setUser(profile);
    }
    return profile;
  }, []);

  useEffect(() => {
    let active = true;
    const restore = async () => {
      const generation = sessionGenerationRef.current;
      const refreshToken = window.sessionStorage.getItem(REFRESH_KEY);
      if (!refreshToken) {
        if (active && sessionGenerationRef.current === generation) {
          setReady(true);
        }
        return;
      }

      try {
        if (!restorationPromiseRef.current) {
          const generation = sessionGenerationRef.current;
          restorationPromiseRef.current = (async () => {
            const token = await renewSession();
            if (sessionGenerationRef.current !== generation) return;
            await fetchProfile(token, generation);
          })();

          const restoration = restorationPromiseRef.current;
          void restoration.then(
            () => {
              if (restorationPromiseRef.current === restoration) {
                restorationPromiseRef.current = null;
              }
            },
            () => {
              if (restorationPromiseRef.current === restoration) {
                restorationPromiseRef.current = null;
              }
            },
          );
        }

        await restorationPromiseRef.current;
      } catch (error) {
        if (active && sessionGenerationRef.current === generation) {
          if (
            error instanceof ApiError &&
            error.status === 401
          ) {
            clearSession();
          }
          setAuthError(
            error instanceof Error
              ? error.message
              : "We could not restore your session.",
          );
        }
      } finally {
        if (active && sessionGenerationRef.current === generation) {
          setReady(true);
        }
      }
    };

    void restore();
    return () => {
      active = false;
    };
  }, [clearSession, fetchProfile, renewSession]);

  const request = useCallback(
    async <T,>(path: string, init?: RequestInit): Promise<T> => {
      if (!accessToken) {
        throw new Error("Please sign in to continue.");
      }

      try {
        return await authorizedRequest<T>(path, accessToken, init);
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 401)) {
          throw error;
        }
        const generation = sessionGenerationRef.current;
        const refreshedToken = await renewSession();
        await fetchProfile(refreshedToken, generation);
        return authorizedRequest<T>(path, refreshedToken, init);
      }
    },
    [accessToken, fetchProfile, renewSession],
  );

  const acceptTokens = useCallback(
    async (tokens: TokenResponse, generation: number) => {
      try {
        const token = storeSession(tokens, generation);
        if (!token) {
          throw new Error("Your session has ended. Please sign in again.");
        }
        await fetchProfile(token, generation);
        if (sessionGenerationRef.current !== generation) return;
        setAuthError(null);
      } catch (error) {
        if (sessionGenerationRef.current === generation) {
          clearSession();
          setAuthError(
            error instanceof Error
              ? error.message
              : "We could not establish your session.",
          );
        }
        throw error;
      }
    },
    [clearSession, fetchProfile, storeSession],
  );

  const signIn = useCallback(
    async (email: string, password: string) => {
      const generation = ++sessionGenerationRef.current;
      refreshPromiseRef.current = null;
      restorationPromiseRef.current = null;
      try {
        const tokens = await apiRequest<TokenResponse>("/auth/login", {
          method: "POST",
          body: JSON.stringify({ email, password }),
        });
        await acceptTokens(tokens, generation);
      } finally {
        if (sessionGenerationRef.current === generation) {
          setReady(true);
        }
      }
    },
    [acceptTokens],
  );

  const register = useCallback(
    async (displayName: string, email: string, password: string) => {
      await apiRequest<User>("/auth/register", {
        method: "POST",
        body: JSON.stringify({ display_name: displayName, email, password }),
      });
      await signIn(email, password);
    },
    [signIn],
  );

  const signOut = useCallback(async () => {
    const refreshToken = window.sessionStorage.getItem(REFRESH_KEY);
    const generation = ++sessionGenerationRef.current;
    refreshPromiseRef.current = null;
    restorationPromiseRef.current = null;
    clearSession();
    try {
      if (refreshToken) {
        await apiRequest("/auth/logout", {
          method: "POST",
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
      }
    } finally {
      if (sessionGenerationRef.current === generation) {
        clearSession();
      }
    }
  }, [clearSession]);

  const value = useMemo(
    () => ({
      user,
      ready,
      authError,
      signIn,
      register,
      signOut,
      request,
    }),
    [authError, ready, register, request, signIn, signOut, user],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider.");
  return context;
}
