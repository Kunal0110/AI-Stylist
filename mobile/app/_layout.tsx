import { useEffect } from 'react';
import { Slot, useRouter, useSegments } from 'expo-router';
import { useAuthStore } from '../src/store/useAuthStore';
import { View, ActivityIndicator } from 'react-native';
import "../global.css";

export default function RootLayout() {
    const { session, isLoading, initialize } = useAuthStore();
    const segments = useSegments();
    const router = useRouter();

    useEffect(() => {
        initialize();
    }, []);

    useEffect(() => {
        if (isLoading) return;

        const inAuthGroup = segments[0] === '(auth)';

        if (!session && !inAuthGroup) {
            // Redirect to sign-in if not logged in
            router.replace('/(auth)/sign-in');
        } else if (session && inAuthGroup) {
            // Redirect to home if logged in and trying to access auth pages
            router.replace('/(tabs)/style');
        }
    }, [session, isLoading, segments]);

    if (isLoading) {
        return (
            <View className="flex-1 items-center justify-center bg-white">
                <ActivityIndicator size="large" color="#000000" />
            </View>
        );
    }

    return <Slot />;
}
