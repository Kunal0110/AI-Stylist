import { useQuery } from '@tanstack/react-query';
import { WardrobeItem } from '../types';
import { WardrobeService } from '../services/wardrobeService';

async function fetchJobStatus(id: string) {
    return await WardrobeService.getItem(id);
}

export function useJobStatus(jobId: string | null) {
    return useQuery({
        queryKey: ['job', jobId],
        queryFn: () => fetchJobStatus(jobId!),
        enabled: !!jobId,
        refetchInterval: (query) => {
            const status = query.state.data?.status;
            if (status === 'completed' || status === 'failed' || status === 'analyzed') {
                return false; // Stop polling
            }
            return 2000; // Poll every 2s
        },
    });
}
