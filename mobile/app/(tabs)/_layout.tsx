import { Tabs } from 'expo-router';
import { Chrome, Camera, User, Sparkles, Shirt } from 'lucide-react-native';
import { COLORS } from '../../src/theme';

export default function TabsLayout() {
    return (
        <Tabs
            screenOptions={{
                headerShown: false,
                tabBarActiveTintColor: COLORS.accentDark,
                tabBarInactiveTintColor: '#64748b',
                tabBarStyle: {
                    borderTopWidth: 1,
                    borderTopColor: COLORS.border,
                    backgroundColor: COLORS.surface,
                    height: 60,
                    paddingBottom: 5,
                },
                tabBarLabelStyle: {
                    fontSize: 12,
                    fontWeight: '500',
                    color: COLORS.textMuted,
                }
            }}
        >
            <Tabs.Screen
                name="style"
                options={{
                    title: 'Home',
                    tabBarIcon: ({ color }) => <Sparkles size={22} color={color} />,
                }}
            />
            <Tabs.Screen
                name="wardrobe"
                options={{
                    title: 'Wardrobe',
                    tabBarIcon: ({ color }) => <Chrome size={22} color={color} />,
                }}
            />
            <Tabs.Screen
                name="try-on"
                options={{
                    title: 'Avatar',
                    tabBarIcon: ({ color }) => <Shirt size={22} color={color} />,
                }}
            />
            <Tabs.Screen
                name="profile"
                options={{
                    title: 'Profile',
                    tabBarIcon: ({ color }) => <User size={22} color={color} />,
                }}
            />
            <Tabs.Screen
                name="camera"
                options={{
                    href: null,
                    title: 'Add Item',
                    tabBarIcon: ({ color }) => <Camera size={22} color={color} />,
                }}
            />
        </Tabs>
    );
}
