import { supabase } from '../lib/supabase';

export interface UserMeasurement {
    id?: string;
    user_id?: string;
    height?: number; // cm
    weight?: number; // kg
    waist?: number;  // cm
    chest?: number;
    hips?: number;
    inseam?: number;
    updated_at?: string;
}

export const MeasurementsService = {
    async getMeasurements() {
        const { data: { user } } = await supabase.auth.getUser();
        if (!user) throw new Error('Not logged in');

        const { data, error } = await supabase
            .from('user_measurements')
            .select('*')
            .eq('user_id', user.id)
            .single();

        if (error && error.code !== 'PGRST116') throw error; // PGRST116 is "Row not found"
        return data as UserMeasurement | null;
    },

    async saveMeasurements(measurements: UserMeasurement) {
        const { data: { user } } = await supabase.auth.getUser();
        if (!user) throw new Error('Not logged in');

        // Check if exists
        const existing = await this.getMeasurements();

        const payload = {
            ...measurements,
            user_id: user.id,
            source: 'manual_app_input',
            updated_at: new Date().toISOString(),
        };

        if (existing?.id) {
            const { data, error } = await supabase
                .from('user_measurements')
                .update(payload)
                .eq('id', existing.id)
                .select()
                .single();
            if (error) throw error;
            return data;
        } else {
            const { data, error } = await supabase
                .from('user_measurements')
                .insert(payload)
                .select()
                .single();
            if (error) throw error;
            return data;
        }
    }
};
