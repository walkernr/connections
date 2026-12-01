import React, { useRef, useLayoutEffect } from 'react';
import { Paper, Typography } from '@mui/material';
import { WordItem } from '../types';

interface WordCardProps {
    item: WordItem;
    onWordClick: () => void;
    isSelected: boolean;
}

export const WordCard: React.FC<WordCardProps> = ({ item, onWordClick, isSelected }) => {
    const textRef = useRef<HTMLSpanElement>(null);
    const containerRef = useRef<HTMLDivElement>(null);

    useLayoutEffect(() => {
        const container = containerRef.current;
        const text = textRef.current;

        if (!container || !text) return;

        const baselineFontSize = 16;
        text.style.fontSize = `${baselineFontSize}px`;

        const padding = 16;
        const containerWidth = container.clientWidth - padding;
        const textWidth = text.scrollWidth;

        if (textWidth > containerWidth) {
            const newFontSize = (baselineFontSize * containerWidth) / textWidth;
            text.style.fontSize = `${Math.max(newFontSize, 8)}px`;
        } else {
            text.style.fontSize = `${baselineFontSize}px`;
        }
    }, [item.word]);

    return (
        <Paper
            ref={containerRef}
            elevation={isSelected ? 12 : 3}
            onClick={onWordClick}
            sx={{
                p: 1,
                textAlign: 'center',
                cursor: 'pointer',
                backgroundColor: isSelected ? 'primary.main' : 'background.paper',
                color: isSelected ? 'background.paper' : 'text.primary',
                transition: 'all 0.2s ease-in-out',
                transform: isSelected ? 'scale(1.05)' : 'scale(1)',
                border: '1px solid',
                borderColor: isSelected ? 'primary.main' : 'grey.800',
                userSelect: 'none',
                '&:hover': { backgroundColor: isSelected ? 'primary.dark' : 'grey.900' },
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                aspectRatio: '2 / 1',
                overflow: 'hidden',
            }}
        >
            <Typography
                ref={textRef}
                component="span"
                sx={{
                    fontWeight: 'bold',
                    textTransform: 'uppercase',
                    transition: 'font-size 0.1s ease-out',
                    whiteSpace: 'nowrap',
                }}
            >
                {item.word}
            </Typography>
        </Paper>
    );
};
