import React, { useMemo, useState, useEffect } from 'react';
import { Canvas, Image, useImage, Path, Skia, Group, Circle } from '@shopify/react-native-skia';
import { View } from 'react-native';
import { WardrobeItem } from '../../types';
import { MeasurementsService, UserMeasurement } from '../../services/measurementsService';

interface FitCanvasProps {
    item: WardrobeItem;
    width: number;
    height: number;
}

export const FitCanvas = ({ item, width, height }: FitCanvasProps) => {
    const image = useImage(item.mask_url || item.image_url);
    const landmarks = item.landmarks;
    const [userMeasurements, setUserMeasurements] = useState<UserMeasurement | null>(null);

    useEffect(() => {
        MeasurementsService.getMeasurements().then(setUserMeasurements).catch(() => { });
    }, []);

    // Create garment path (Red Box) from landmarks
    const garmentPath = useMemo(() => {
        if (!landmarks?.bbox || landmarks.bbox.length !== 4) return null;
        const [xmin, ymin, xmax, ymax] = landmarks.bbox;
        const path = Skia.Path.Make();
        path.addRect({ x: xmin, y: ymin, width: xmax - xmin, height: ymax - ymin });
        return path;
    }, [landmarks]);

    // Create user path (Green Line/Box) - Simulating "Perfect Fit" relative to garment
    const userPath = useMemo(() => {
        if (!landmarks?.bbox || landmarks.bbox.length !== 4) return null;
        const [xmin, ymin, xmax, ymax] = landmarks.bbox;
        const center = (xmin + xmax) / 2;
        const garmentWidth = xmax - xmin;

        // Default simulation: 90% width (Loose fit)
        let userWidth = garmentWidth * 0.9;

        // If we have real measurements, use them!
        // Example: User Waist 80cm vs Garment Waist 84cm (from anchor)
        // ratio = 80/84 = 0.95
        if (userMeasurements?.waist && item.anchor_measurement) {
            const ratio = userMeasurements.waist / item.anchor_measurement;
            // Clamp ratio to avoid drawing explosion
            const safeRatio = Math.max(0.5, Math.min(1.5, ratio));
            userWidth = garmentWidth * safeRatio;
        }

        const userLeft = center - userWidth / 2;
        // const userRight = center + userWidth / 2;

        const path = Skia.Path.Make();
        // Draw box representing user torso inside garment
        path.addRect({ x: userLeft, y: ymin + 20, width: userWidth, height: ymax - ymin - 40 });
        return path;
    }, [landmarks, userMeasurements, item.anchor_measurement]);

    if (!image) {
        return <View style={{ width, height, backgroundColor: '#f3f4f6' }} />;
    }

    // Calculate scaling to fit image in canvas (contain)
    const imgW = image.width();
    const imgH = image.height();
    const scale = Math.min(width / imgW, height / imgH);
    const x = (width - imgW * scale) / 2;
    const y = (height - imgH * scale) / 2;

    return (
        <Canvas style={{ width, height }}>
            <Group transform={[{ translateX: x }, { translateY: y }, { scale }]}>
                <Image image={image} x={0} y={0} width={imgW} height={imgH} fit="contain" />

                {/* Render Keypoints */}
                {landmarks?.keypoints && Object.entries(landmarks.keypoints).map(([key, val]: [string, any]) => (
                    <Circle key={key} cx={val[0]} cy={val[1]} r={5} color="red" style="fill" />
                ))}

                {/* Render Garment Outline (Red) */}
                {garmentPath && (
                    <Path
                        path={garmentPath}
                        color="rgba(255, 0, 0, 0.5)"
                        style="stroke"
                        strokeWidth={4}
                    />
                )}

                {/* Render User Body Outline (Green) */}
                {userPath && (
                    <Path
                        path={userPath}
                        color="rgba(0, 255, 0, 0.7)"
                        style="stroke"
                        strokeWidth={4}
                    />
                )}
            </Group>
        </Canvas>
    );
};
