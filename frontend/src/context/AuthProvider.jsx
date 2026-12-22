import { useEffect, useState } from "react";
import { getSession, logout, saveSession } from "../auth";
import AuthContext from "./auth-context";

export default function AuthProvider({ children }) {
  const [session, setSession] = useState(getSession);

  useEffect(() => {
    const syncSession = () => setSession(getSession());
    window.addEventListener("skillora:auth", syncSession);
    return () => window.removeEventListener("skillora:auth", syncSession);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        ...session,
        signIn: saveSession,
        signOut: logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}
