import React, { useState, useEffect } from 'react';
import {
    Box,
    Button,
    Chip,
    CircularProgress,
    TextField,
    Typography,
} from '@mui/material';
import ContentCopyIcon from '@mui/icons-material/ContentCopy';
import CheckIcon from '@mui/icons-material/Check';
import { Game, GameState, TrueConnection } from '../types';
import {
    buildShareableResults,
    formatModelName,
    formatThinkingLevel,
} from '../utils/formatting';
import { GoogleIcon } from './GoogleIcon';
import { SolvedConnection } from './SolvedConnection';

interface GameEndScreenProps {
    gameState: GameState;
    fullGameSolution: Game | null;
    onPlayAgain: () => void;
    themeText: string;
    setThemeText: (val: string) => void;
    onExitGame: () => void;
}

export const GameEndScreen: React.FC<GameEndScreenProps> = ({
    gameState, fullGameSolution, onPlayAgain, themeText, setThemeText, onExitGame
}: GameEndScreenProps) => {
    const [revealedConnections, setRevealedConnections] = useState<TrueConnection[]>([]);
    const [copied, setCopied] = useState(false);

    useEffect(() => {
        if (!fullGameSolution) return;

        const foundConnectionsList: TrueConnection[] = gameState.true_connections || [];
        const foundDescriptions = new Set<string>(foundConnectionsList.map((c: TrueConnection) => c.description));
        const unfoundConnections = fullGameSolution.true_connections.filter((c: TrueConnection) => !foundDescriptions.has(c.description));

        const difficultyOrder: Record<string, number> = { straightforward: 1, challenging: 2, subtle: 3, tricky: 4 };
        const sortedUnfound = [...unfoundConnections].sort((a: TrueConnection, b: TrueConnection) =>
            (difficultyOrder[a.difficulty.toLowerCase()] || 5) - (difficultyOrder[b.difficulty.toLowerCase()] || 5)
        );
        const finalSolutionOrder = [...foundConnectionsList, ...sortedUnfound];
        let delay = 0;
        const timers: ReturnType<typeof setTimeout>[] = [];

        finalSolutionOrder.forEach((conn: TrueConnection) => {
            const isFound = foundConnectionsList.some((f: TrueConnection) => f.description === conn.description);
            delay += isFound ? 200 : 1200;
            timers.push(
                setTimeout(() => {
                    setRevealedConnections((prev) => {
                        if (prev.some((p: TrueConnection) => p.description === conn.description)) return prev;
                        return [...prev, conn];
                    });
                }, delay)
            );
        });

        return () => {
            timers.forEach((t) => clearTimeout(t));
        };
    }, [fullGameSolution, gameState]);

    const handleShareResults = async () => {
        if (!fullGameSolution) return;
        const shareText = buildShareableResults(gameState, fullGameSolution);
        try {
            await navigator.clipboard.writeText(shareText);
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
        } catch (err) {
            console.error('Failed to copy results to clipboard:', err);
        }
    };

    return (
        <Box sx={{ textAlign: 'center', py: 4 }}>
            <Typography variant="h4" sx={{ fontWeight: 'bold' }} gutterBottom>
                {gameState.won ? 'Congratulations!' : 'Next time!'}
            </Typography>
            <Box sx={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                gap: 1.5,
                mb: 3,
                mt: 1,
                p: 2,
                bgcolor: 'rgba(255, 255, 255, 0.02)',
                borderRadius: 3,
                border: '1px solid rgba(255, 255, 255, 0.08)',
                boxShadow: '0 8px 32px 0 rgba(0, 0, 0, 0.2)',
                maxWidth: 400,
                mx: 'auto'
            }}>
                {gameState.theme && (
                    <Typography
                        variant="subtitle1"
                        sx={{
                            fontWeight: 800,
                            color: '#03dac6',
                            letterSpacing: '0.08em',
                            textTransform: 'uppercase',
                            fontStyle: 'italic',
                            textShadow: '0 0 10px rgba(3, 218, 198, 0.2)'
                        }}
                    >
                        Theme: {gameState.theme}
                    </Typography>
                )}
                <Box sx={{
                    display: 'flex',
                    gap: 1,
                    flexWrap: 'wrap',
                    justifyContent: 'center',
                    alignItems: 'center'
                }}>
                    <Chip
                        label={formatModelName(gameState.model_name)}
                        size="small"
                        sx={{ bgcolor: 'rgba(187, 134, 252, 0.1)', color: '#bb86fc', fontWeight: 'bold', fontSize: '0.75rem', borderRadius: 1.5, border: '1px solid rgba(187, 134, 252, 0.2)' }}
                    />
                    <Chip
                        label={`Thinking: ${formatThinkingLevel(gameState.model_thinking_level)}`}
                        size="small"
                        sx={{ bgcolor: 'rgba(206, 147, 216, 0.1)', color: '#ce93d8', fontWeight: 'bold', fontSize: '0.75rem', borderRadius: 1.5, border: '1px solid rgba(206, 147, 216, 0.2)' }}
                    />
                    <Chip
                        label={`Temp: ${gameState.model_generation_temperature}`}
                        size="small"
                        sx={{ bgcolor: 'rgba(129, 199, 132, 0.1)', color: '#81c784', fontWeight: 'bold', fontSize: '0.75rem', borderRadius: 1.5, border: '1px solid rgba(129, 199, 132, 0.2)' }}
                    />
                    <Chip
                        icon={<GoogleIcon sx={{ fontSize: '0.85rem !important', color: (gameState.use_google_search ?? false) ? '#4285f4 !important' : 'inherit' }} />}
                        label={(gameState.use_google_search ?? false) ? 'Search: On' : 'Search: Off'}
                        size="small"
                        sx={{
                            bgcolor: (gameState.use_google_search ?? false) ? 'rgba(66, 133, 244, 0.1)' : 'rgba(255, 255, 255, 0.05)',
                            color: (gameState.use_google_search ?? false) ? '#4285f4' : 'text.disabled',
                            fontWeight: 'bold',
                            fontSize: '0.75rem',
                            borderRadius: 1.5,
                            border: (gameState.use_google_search ?? false) ? '1px solid rgba(66, 133, 244, 0.3)' : '1px solid rgba(255, 255, 255, 0.1)'
                        }}
                    />
                </Box>
            </Box>
            <Box sx={{ my: 2 }}>
                {!fullGameSolution && <CircularProgress sx={{ mb: 2 }} />}
                {revealedConnections.map((conn, index: number) => (
                    <SolvedConnection key={index} connection={conn} />
                ))}
            </Box>

            <Box sx={{ mt: 2, mb: 1 }}>
                <Button
                    variant="outlined"
                    color={copied ? 'success' : 'secondary'}
                    startIcon={copied ? <CheckIcon /> : <ContentCopyIcon />}
                    onClick={handleShareResults}
                    disabled={!fullGameSolution}
                    sx={{ borderRadius: 1.5, fontWeight: 'bold' }}
                >
                    {copied ? 'Copied Results!' : 'Share Results'}
                </Button>
            </Box>

            <Box sx={{ width: '100%', maxWidth: 320, mx: 'auto', mt: 3, mb: 2 }}>
                <TextField
                    fullWidth
                    label="Next Puzzle Theme (Optional)"
                    placeholder="e.g. Space Exploration, Cooking, Retro"
                    value={themeText}
                    onChange={(e: React.ChangeEvent<HTMLInputElement>) => setThemeText(e.target.value)}
                    variant="outlined"
                    size="small"
                    helperText="Provide a theme to orient the next puzzle"
                    sx={{
                        '& .MuiOutlinedInput-root': {
                            borderRadius: 1.5,
                        }
                    }}
                />
            </Box>
            <Box sx={{ display: 'flex', justifyContent: 'center', gap: 2, mt: 2 }}>
                <Button
                    variant="outlined"
                    color="inherit"
                    size="large"
                    onClick={onExitGame}
                    sx={{ borderRadius: 1.5, fontWeight: 'bold' }}
                >
                    Exit to Home
                </Button>
                <Button
                    variant="contained"
                    color="primary"
                    size="large"
                    onClick={onPlayAgain}
                    sx={{ borderRadius: 1.5, fontWeight: 'bold' }}
                >
                    Play Again
                </Button>
            </Box>
        </Box>
    );
};
