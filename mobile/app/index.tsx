import { View, Text } from 'react-native';
import { StatusBar } from 'expo-status-bar';

export default function Home() {
    return (
        <View className="flex-1 items-center justify-center bg-white">
            <Text className="text-2xl font-bold text-gray-800">AI Stylist Mobile</Text>
            <Text className="text-gray-500 mt-2">Sprint 6: MVP</Text>
            <StatusBar style="auto" />
        </View>
    );
}
