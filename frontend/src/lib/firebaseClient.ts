"use client";

import { getApp, getApps, initializeApp, type FirebaseApp } from "firebase/app";
import { getAnalytics, isSupported } from "firebase/analytics";

const firebaseConfig = {
  apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY || "AIzaSyCr7rUTn2stJj7Wy2xmG35A0mSzugufLRQ",
  authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN || "kaarya-agent.firebaseapp.com",
  databaseURL:
    process.env.NEXT_PUBLIC_FIREBASE_DATABASE_URL ||
    "https://kaarya-agent-default-rtdb.firebaseio.com",
  projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID || "kaarya-agent",
  storageBucket: process.env.NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET || "kaarya-agent.firebasestorage.app",
  messagingSenderId: process.env.NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID || "334892708920",
  appId: process.env.NEXT_PUBLIC_FIREBASE_APP_ID || "1:334892708920:web:468564f49e582d4e2c62cd",
  measurementId: process.env.NEXT_PUBLIC_FIREBASE_MEASUREMENT_ID || "G-6YV928RKW9",
};

let cachedApp: FirebaseApp | null = null;

export async function initFirebaseBrowser(): Promise<FirebaseApp | null> {
  if (typeof window === "undefined") {
    return null;
  }
  if (!cachedApp) {
    cachedApp = getApps().length > 0 ? getApp() : initializeApp(firebaseConfig);
  }
  try {
    if (await isSupported()) {
      getAnalytics(cachedApp);
    }
  } catch {
    // Analytics unsupported or blocked by browser privacy settings; non-fatal
  }
  return cachedApp;
}
