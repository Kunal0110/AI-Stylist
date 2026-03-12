import { create } from 'zustand';
import { Session } from '@supabase/supabase-js';
import { supabase } from '../lib/supabase';

interface AuthState {
    session: Session | null;
    isLoading: boolean;
    setSession: (session: Session | null) => void;
    signOut: () => Promise<void>;
    initialize: () => Promise<void>;
}

export const useAuthStore = create<AuthState>((set) => ({
    session: null,
    isLoading: true,
    setSession: (session) => set({ session }),
    signOut: async () => {
        await supabase.auth.signOut();
        set({ session: null });
    },
    initialize: async () => {
        const { data: { session } } = await supabase.auth.getSession();
        set({ session, isLoading: false });

        // Listen for changes
        supabase.auth.onAuthStateChange((_event, session) => {
            set({ session });
        });
    },
}));
