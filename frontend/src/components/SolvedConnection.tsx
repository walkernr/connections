import React from 'react';
import { Fade, Paper, Typography } from '@mui/material';
import { TrueConnection } from '../types';
import { difficultyColors } from '../utils/formatting';

interface SolvedConnectionProps {
    connection: TrueConnection;
}

export const SolvedConnection: React.FC<SolvedConnectionProps> = ({ connection }) => {
    const colorStyle = difficultyColors[connection.difficulty.toLowerCase()] || { background: '#808080', text: '#ffffff' };
    return (
        <Fade in={true} timeout={500}>
            <Paper
                elevation={6}
                sx={{ p: 2, mb: 1, backgroundColor: colorStyle.background, color: colorStyle.text, textAlign: 'center' }}
            >
                <Typography variant="h6" sx={{ fontWeight: 'bold', textTransform: 'uppercase', fontSize: '1rem', letterSpacing: '0.05em' }}>
                    {connection.description}
                </Typography>
                <Typography variant="body1" sx={{ mt: 0.5 }}>{connection.entries.join(', ')}</Typography>
            </Paper>
        </Fade>
    );
};
