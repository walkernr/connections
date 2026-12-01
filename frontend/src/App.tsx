import React, { useState, useEffect, useCallback, useRef, useLayoutEffect } from 'react';
import axios from 'axios';
import {
    Container,
    Typography,
    Grid,
    Button,
    Paper,
    Box,
    CircularProgress,
    Alert,
    Snackbar,
    Fade,
    ThemeProvider,
    createTheme,
    CssBaseline,
    IconButton,
    Dialog,
    DialogTitle,
    DialogContent,
    DialogActions,
    Slider,
    Select,
    MenuItem,
    FormControl,
    InputLabel,
    TextField,
    Tabs,
    Tab,
    Card,
    CardContent,
    Avatar,
    Chip,
    LinearProgress,
    Switch,
    SvgIcon,
    SvgIconProps,
} from '@mui/material';
import SettingsIcon from '@mui/icons-material/Settings';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import PersonIcon from '@mui/icons-material/Person';
import EmojiEventsIcon from '@mui/icons-material/EmojiEvents';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import BarChartIcon from '@mui/icons-material/BarChart';
import StarIcon from '@mui/icons-material/Star';
import QueryStatsIcon from '@mui/icons-material/QueryStats';

const GoogleIcon = (props: SvgIconProps) => (
    <SvgIcon {...props} viewBox="0 0 24 24">
        <path
            d="M21.35 11.1h-9.17v2.73h6.51c-.33 3.81-3.5 5.44-6.5 5.44C8.36 19.27 5 16.25 5 12c0-4.1 3.2-7.27 7.2-7.27 3.09 0 4.9 1.97 4.9 1.97L19 4.72S16.56 2 12.1 2C6.42 2 2.03 6.8 2.03 12c0 5.05 4.13 10 10.22 10 5.35 0 9.25-3.67 9.25-9.09 0-1.15-.15-1.81-.15-1.81z"
            fill="currentColor"
        />
    </SvgIcon>
);

// --- Configuration ---
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://10.0.0.119:8000';

// --- Helpers ---
const MODEL_DISPLAY_NAMES: Record<string, string> = {
    'gemini-4-hydrogen': 'Gemini 4 Hydrogen',
    'gemini-4-neon': 'Gemini 4 Neon',
    'gemini-4-carbon': 'Gemini 4 Carbon',
    'gemini-3.8-flash': 'Gemini 3.8 Flash',
    'gemini-3.5-flash-lite': 'Gemini 3.5 Flash Lite',
    'gemini-3.5-flash': 'Gemini 3.5 Flash',
    'gemini-3.1-pro-preview': 'Gemini 3.1 Pro Preview',
    'gemini-3.1-flash-lite': 'Gemini 3.1 Flash Lite',
};

const formatModelName = (name: string) => {
    if (!name) return 'Unknown Model';
    return MODEL_DISPLAY_NAMES[name] || name;
};

const formatThinkingLevel = (level: string) => {
    if (!level) return 'Low';
    const upper = level.toUpperCase();
    if (upper === 'XHIGH') return 'Extra High';
    const lower = upper.toLowerCase();
    return lower.charAt(0).toUpperCase() + lower.slice(1);
};

// --- TypeScript Type Definitions ---
interface TrueConnection {
    difficulty: string;
    description: string;
    entries: string[];
}

interface Game {
    player_id: string;
    game_id: string;
    model_name: string;
    model_thinking_level: string;
    model_generation_temperature: number;
    max_creation_retries: number;
    n_connections: number;
    n_entries: number;
    max_mistakes: number;
    true_connections: TrueConnection[];
    creation_tries: number;
    theme?: string | null;
    use_google_search?: boolean;
}

interface FalseConnection {
    entries: string[];
    one_away: boolean;
}

interface GameState {
    player_id: string;
    game_id: string;
    model_name: string;
    model_thinking_level: string;
    model_generation_temperature: number;
    max_creation_retries: number;
    n_connections: number;
    n_entries: number;
    max_mistakes: number;
    creation_tries: number;
    mistakes: number;
    won: boolean;
    lost: boolean;
    remaining_entries: string[];
    turn_count: number;
    true_connections: TrueConnection[];
    false_connections: FalseConnection[];
    theme?: string | null;
    use_google_search?: boolean;
}

interface Player {
    player_id: string;
    games_created: number;
    games_played: number;
    games_won: number;
    games_lost: number;
    zero_mistakes: number;
    one_mistake: number;
    two_mistakes: number;
    three_mistakes: number;
    four_mistakes: number;
    tricky_first: number;
    subtle_first: number;
    challenging_first: number;
    straightforward_first: number;
    submissions: number;
    correct_submissions: number;
    repeat_submissions: number;
    one_away_submissions: number;
    invalid_submissions: number;
    incorrect_submissions: number;
}

interface GameGenerationEvent {
    type: string;
    message?: string;
    data?: Game;
}

// --- MUI Theme and Styling ---
const theme = createTheme({
    palette: {
        mode: 'dark',
        background: { default: '#121212', paper: '#1e1e1e' },
        primary: { main: '#bb86fc' },
        secondary: { main: '#03dac6' },
    },
    typography: {
        fontFamily: 'Roboto, sans-serif',
        h3: { fontWeight: 700, letterSpacing: '0.05em', padding: '24px 0' },
        h6: { fontWeight: 500 },
    },
});

const difficultyColors: Record<string, { background: string; text: string }> = {
    straightforward: { background: '#f8e71c', text: '#000000' },
    challenging: { background: '#a4c639', text: '#000000' },
    subtle: { background: '#4a90e2', text: '#ffffff' },
    tricky: { background: '#9013fe', text: '#ffffff' },
};

// --- Typed Component Props ---
interface WordItem {
    id: string;
    word: string;
}

interface WordCardProps {
    item: WordItem;
    onWordClick: () => void;
    isSelected: boolean;
}

interface SolvedConnectionProps {
    connection: TrueConnection;
}

const WordCard: React.FC<WordCardProps> = ({ item, onWordClick, isSelected }) => {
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

const SolvedConnection: React.FC<SolvedConnectionProps> = ({ connection }) => {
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

interface GameEndScreenProps {
    gameState: GameState;
    fullGameSolution: Game | null;
    onPlayAgain: () => void;
    themeText: string;
    setThemeText: (val: string) => void;
    onExitGame: () => void;
}

const GameEndScreen: React.FC<GameEndScreenProps> = ({
    gameState, fullGameSolution, onPlayAgain, themeText, setThemeText, onExitGame
}: GameEndScreenProps) => {
    const [revealedConnections, setRevealedConnections] = useState<TrueConnection[]>([]);

    useEffect(() => {
        if (!fullGameSolution) return;

        const foundConnectionsList: TrueConnection[] = gameState.true_connections || [];
        const foundDescriptions = new Set<string>(foundConnectionsList.map((c: TrueConnection) => c.description));
        const unfoundConnections = fullGameSolution.true_connections.filter((c: TrueConnection) => !foundDescriptions.has(c.description));

        const difficultyOrder: Record<string, number> = { straightforward: 1, challenging: 2, subtle: 3, tricky: 4 };
        const sortedUnfound = unfoundConnections.sort((a: TrueConnection, b: TrueConnection) =>
            (difficultyOrder[a.difficulty.toLowerCase()] || 5) - (difficultyOrder[b.difficulty.toLowerCase()] || 5)
        );
        const finalSolutionOrder = [...foundConnectionsList, ...sortedUnfound];
        let delay = 0;

        finalSolutionOrder.forEach((conn: TrueConnection) => {
            const isFound = foundConnectionsList.some((f: TrueConnection) => f.description === conn.description);
            delay += isFound ? 200 : 1200;
            setTimeout(() => {
                setRevealedConnections(prev => {
                    if (prev.some((p: TrueConnection) => p.description === conn.description)) return prev;
                    return [...prev, conn];
                });
            }, delay);
        });
    }, [fullGameSolution, gameState]);

    return (
        <Box sx={{ textAlign: 'center', py: 4 }}>
            <Typography variant="h4" sx={{ fontWeight: 'bold' }} gutterBottom>
                {gameState.won ? "Congratulations!" : "Next time!"}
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

            <Box sx={{ width: '100%', maxWidth: 320, mx: 'auto', mt: 3, mb: 2 }}>
                <TextField
                    fullWidth
                    label="Next Puzzle Theme (Optional)"
                    placeholder="e.g. Space Exploration, Cooking, Retro"
                    value={themeText}
                    onChange={(e: any) => setThemeText(e.target.value)}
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

// --- Player Stats Screen Component ---
interface PlayerStatsProps {
    player: Player | null;
}

const PlayerStatsScreen: React.FC<PlayerStatsProps> = ({ player }) => {
    if (!player) {
        return (
            <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', py: 8 }}>
                <CircularProgress />
                <Typography sx={{ mt: 2 }}>Loading player profile...</Typography>
            </Box>
        );
    }

    const winRate = player.games_played > 0 ? Math.round((player.games_won / player.games_played) * 100) : 0;
    const submissionAccuracy = player.submissions > 0 ? Math.round((player.correct_submissions / player.submissions) * 100) : 0;

    return (
        <Fade in={true} timeout={500}>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3, pb: 4 }}>
                {/* Profile Header */}
                <Card sx={{ background: 'linear-gradient(135deg, #1e1e1e 0%, #2a1b3d 100%)', border: '1px solid #443360', borderRadius: 3 }}>
                    <CardContent sx={{ display: 'flex', alignItems: 'center', gap: 2, p: 3 }}>
                        <Avatar sx={{ bgcolor: 'primary.main', width: 56, height: 56, boxShadow: '0px 4px 10px rgba(187, 134, 252, 0.4)' }}>
                            <PersonIcon fontSize="large" />
                        </Avatar>
                        <Box sx={{ flexGrow: 1 }}>
                            <Typography variant="h5" sx={{ fontWeight: 'bold', color: 'text.primary', overflowWrap: 'anywhere' }}>
                                {player.player_id}
                            </Typography>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 0.5 }}>
                                <Chip
                                    label={player.player_id === 'local-player' ? 'Local Developer' : 'Authenticated via IAP'}
                                    size="small"
                                    color={player.player_id === 'local-player' ? 'default' : 'primary'}
                                    variant="outlined"
                                    sx={{ borderRadius: 1 }}
                                />
                            </Box>
                        </Box>
                    </CardContent>
                </Card>

                {/* Overall Stats Grid */}
                <Grid container spacing={2}>
                    <Grid size={6}>
                        <Card sx={{ bgcolor: 'background.paper', borderRadius: 2, border: '1px solid', borderColor: 'grey.800', textAlign: 'center', p: 2 }}>
                            <EmojiEventsIcon color="primary" sx={{ fontSize: 32, mb: 1 }} />
                            <Typography variant="body2" color="text.secondary">Perfect Games</Typography>
                            <Typography variant="h4" sx={{ fontWeight: 'bold', mt: 0.5, color: '#ffb300' }}>
                                {player.zero_mistakes}
                            </Typography>
                        </Card>
                    </Grid>
                    <Grid size={6}>
                        <Card sx={{ bgcolor: 'background.paper', borderRadius: 2, border: '1px solid', borderColor: 'grey.800', textAlign: 'center', p: 2 }}>
                            <TrendingUpIcon color="secondary" sx={{ fontSize: 32, mb: 1 }} />
                            <Typography variant="body2" color="text.secondary">Win Rate</Typography>
                            <Typography variant="h4" sx={{ fontWeight: 'bold', mt: 0.5, color: 'secondary.main' }}>
                                {winRate}%
                            </Typography>
                        </Card>
                    </Grid>
                </Grid>

                {/* Detailed Game Play Stats */}
                <Card sx={{ bgcolor: 'background.paper', borderRadius: 3, border: '1px solid', borderColor: 'grey.800' }}>
                    <CardContent sx={{ p: 3 }}>
                        <Typography variant="h6" sx={{ fontWeight: 'bold', mb: 2, display: 'flex', alignItems: 'center', gap: 1 }}>
                            <BarChartIcon /> Game Records
                        </Typography>
                        <Grid container spacing={2} sx={{ mb: 2 }}>
                            <Grid size={4} sx={{ textAlign: 'center' }}>
                                <Typography variant="h5" sx={{ fontWeight: 'bold' }}>{player.games_played}</Typography>
                                <Typography variant="caption" color="text.secondary">Played</Typography>
                            </Grid>
                            <Grid size={4} sx={{ textAlign: 'center' }}>
                                <Typography variant="h5" sx={{ fontWeight: 'bold', color: '#4caf50' }}>{player.games_won}</Typography>
                                <Typography variant="caption" color="text.secondary">Won</Typography>
                            </Grid>
                            <Grid size={4} sx={{ textAlign: 'center' }}>
                                <Typography variant="h5" sx={{ fontWeight: 'bold', color: '#f44336' }}>{player.games_lost}</Typography>
                                <Typography variant="caption" color="text.secondary">Lost</Typography>
                            </Grid>
                        </Grid>
                        <Box sx={{ mt: 3 }}>
                            <Typography variant="body2" color="text.secondary" sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.5 }}>
                                <span>Submission Accuracy</span>
                                <strong>{submissionAccuracy}% ({player.correct_submissions}/{player.submissions})</strong>
                            </Typography>
                            <LinearProgress variant="determinate" value={submissionAccuracy} color="primary" sx={{ height: 8, borderRadius: 4 }} />
                        </Box>
                    </CardContent>
                </Card>

                {/* Mistake Distribution */}
                <Card sx={{ bgcolor: 'background.paper', borderRadius: 3, border: '1px solid', borderColor: 'grey.800' }}>
                    <CardContent sx={{ p: 3 }}>
                        <Typography variant="h6" sx={{ fontWeight: 'bold', mb: 2, display: 'flex', alignItems: 'center', gap: 1 }}>
                            <QueryStatsIcon /> Mistake Distribution
                        </Typography>
                        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                            {[
                                { label: '0 Mistakes (Perfect)', value: player.zero_mistakes, color: '#4caf50' },
                                { label: '1 Mistake', value: player.one_mistake, color: '#8caf50' },
                                { label: '2 Mistakes', value: player.two_mistakes, color: '#ffeb3b' },
                                { label: '3 Mistakes', value: player.three_mistakes, color: '#ff9800' },
                                { label: '4 Mistakes (Lost)', value: player.four_mistakes, color: '#f44336' }
                            ].map((item, idx) => {
                                const maxVal = Math.max(
                                    player.zero_mistakes || 0,
                                    player.one_mistake || 0,
                                    player.two_mistakes || 0,
                                    player.three_mistakes || 0,
                                    player.four_mistakes || 0,
                                    1
                                );
                                const percentage = maxVal > 0 ? ((item.value || 0) / maxVal) * 100 : 0;
                                return (
                                    <Box key={idx}>
                                        <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.5 }}>
                                            <Typography variant="body2" sx={{ fontWeight: 'medium' }}>{item.label}</Typography>
                                            <Typography variant="body2" sx={{ fontWeight: 'bold' }}>{item.value}</Typography>
                                        </Box>
                                        <Box sx={{ width: '100%', bgcolor: '#333', height: 8, borderRadius: 4, overflow: 'hidden' }}>
                                            <Box sx={{ width: `${percentage}%`, bgcolor: item.color, height: '100%', borderRadius: 4, transition: 'width 0.5s ease-in-out' }} />
                                        </Box>
                                    </Box>
                                );
                            })}
                        </Box>
                    </CardContent>
                </Card>

                {/* Categories Discovered First */}
                <Card sx={{ bgcolor: 'background.paper', borderRadius: 3, border: '1px solid', borderColor: 'grey.800' }}>
                    <CardContent sx={{ p: 3 }}>
                        <Typography variant="h6" sx={{ fontWeight: 'bold', mb: 2, display: 'flex', alignItems: 'center', gap: 1 }}>
                            <StarIcon sx={{ color: '#ffb300' }} /> First Discovered Categories
                        </Typography>
                        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                            Tracks which connection difficulty you solved first in each game session:
                        </Typography>
                        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                            {[
                                { label: 'Straightforward', value: player.straightforward_first, color: '#f8e71c', textColor: '#000000' },
                                { label: 'Challenging', value: player.challenging_first, color: '#a4c639', textColor: '#000000' },
                                { label: 'Subtle', value: player.subtle_first, color: '#4a90e2', textColor: '#ffffff' },
                                { label: 'Tricky', value: player.tricky_first, color: '#9013fe', textColor: '#ffffff' }
                            ].map((item, idx) => {
                                const maxVal = Math.max(
                                    player.straightforward_first || 0,
                                    player.challenging_first || 0,
                                    player.subtle_first || 0,
                                    player.tricky_first || 0,
                                    1
                                );
                                const percentage = maxVal > 0 ? ((item.value || 0) / maxVal) * 100 : 0;
                                return (
                                    <Box key={idx}>
                                        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 0.5 }}>
                                            <Chip label={item.label} sx={{ bgcolor: item.color, color: item.textColor, fontWeight: 'bold', width: 140 }} size="small" />
                                            <Typography variant="body2" sx={{ fontWeight: 'bold' }}>{item.value}</Typography>
                                        </Box>
                                        <Box sx={{ width: '100%', bgcolor: '#333', height: 8, borderRadius: 4, overflow: 'hidden' }}>
                                            <Box sx={{ width: `${percentage}%`, bgcolor: item.color, height: '100%', borderRadius: 4, transition: 'width 0.5s ease-in-out' }} />
                                        </Box>
                                    </Box>
                                );
                            })}
                        </Box>
                    </CardContent>
                </Card>

                {/* Play Details */}
                <Card sx={{ bgcolor: 'background.paper', borderRadius: 3, border: '1px solid', borderColor: 'grey.800' }}>
                    <CardContent sx={{ p: 3 }}>
                        <Typography variant="h6" sx={{ fontWeight: 'bold', mb: 1, display: 'flex', alignItems: 'center', gap: 1 }}>
                            <QueryStatsIcon /> Submission Details
                        </Typography>
                        <Typography variant="subtitle1" color="text.secondary" sx={{ fontWeight: 'medium', mb: 2 }}>
                            Total Submissions: <strong style={{ color: '#fff' }}>{player.submissions}</strong>
                        </Typography>
                        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                            {[
                                { label: 'Correct Guesses', value: player.correct_submissions, color: '#4caf50' },
                                { label: 'One-Away Guesses', value: player.one_away_submissions, color: '#ffb300' },
                                { label: 'Repeat Guesses', value: player.repeat_submissions, color: '#2196f3' },
                                { label: 'Incorrect Guesses', value: player.incorrect_submissions, color: '#f44336' }
                            ].map((item, idx) => {
                                const maxVal = Math.max(
                                    player.correct_submissions || 0,
                                    player.one_away_submissions || 0,
                                    player.repeat_submissions || 0,
                                    player.incorrect_submissions || 0,
                                    1
                                );
                                const percentage = maxVal > 0 ? ((item.value || 0) / maxVal) * 100 : 0;
                                return (
                                    <Box key={idx}>
                                        <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.5 }}>
                                            <Typography variant="body2" sx={{ fontWeight: 'medium' }}>{item.label}</Typography>
                                            <Typography variant="body2" sx={{ fontWeight: 'bold' }}>{item.value}</Typography>
                                        </Box>
                                        <Box sx={{ width: '100%', bgcolor: '#333', height: 8, borderRadius: 4, overflow: 'hidden' }}>
                                            <Box sx={{ width: `${percentage}%`, bgcolor: item.color, height: '100%', borderRadius: 4, transition: 'width 0.5s ease-in-out' }} />
                                        </Box>
                                    </Box>
                                );
                            })}
                        </Box>
                    </CardContent>
                </Card>
            </Box>
        </Fade>
    );
};

interface SettingsDialogProps {
    open: boolean;
    onClose: () => void;
    nConnections: number;
    setNConnections: (val: number) => void;
    nEntries: number;
    setNEntries: (val: number) => void;
    thinkingLevel: string;
    setThinkingLevel: (val: string) => void;
    maxMistakes: number;
    setMaxMistakes: (val: number) => void;
    modelName: string;
    setModelName: (val: string) => void;
    temperature: number;
    setTemperature: (val: number) => void;
    themeText: string;
    setThemeText: (val: string) => void;
    useGoogleSearch: boolean;
    setUseGoogleSearch: (val: boolean) => void;
}

const SettingsDialog: React.FC<SettingsDialogProps> = ({
    open, onClose, nConnections, setNConnections, nEntries, setNEntries,
    thinkingLevel, setThinkingLevel, maxMistakes, setMaxMistakes,
    modelName, setModelName, temperature, setTemperature,
    themeText, setThemeText, useGoogleSearch, setUseGoogleSearch
}: SettingsDialogProps) => {
    const allowsXHigh = modelName === 'gemini-4-hydrogen' || modelName === 'gemini-4-neon';

    useEffect(() => {
        if (thinkingLevel === 'MINIMAL') {
            setThinkingLevel('LOW');
        } else if (!allowsXHigh && thinkingLevel === 'XHIGH') {
            setThinkingLevel('HIGH');
        }
    }, [modelName, thinkingLevel, setThinkingLevel, allowsXHigh]);

    return (
        <Dialog open={open} onClose={onClose}>
            <DialogTitle>Game Settings</DialogTitle>
            <DialogContent sx={{ width: 300 }}>
                <Box sx={{ mt: 1, mb: 2 }}>
                    <TextField
                        fullWidth
                        label="Puzzle Theme (Optional)"
                        placeholder="e.g. Space, Movies, Cooking"
                        value={themeText}
                        onChange={(e: any) => setThemeText(e.target.value)}
                        variant="outlined"
                        size="small"
                        helperText="Orient puzzle around a custom theme"
                    />
                </Box>
                <Box>
                    <FormControl fullWidth>
                        <InputLabel>Model</InputLabel>
                        <Select
                            value={modelName}
                            label="Model"
                            onChange={(e: any) => setModelName(e.target.value as string)}
                        >
                            <MenuItem value="gemini-4-hydrogen">Gemini 4 Hydrogen</MenuItem>
                            <MenuItem value="gemini-4-neon">Gemini 4 Neon</MenuItem>
                            <MenuItem value="gemini-4-carbon">Gemini 4 Carbon</MenuItem>
                        </Select>
                    </FormControl>
                </Box>
                <Box sx={{ mt: 2 }}>
                    <Typography gutterBottom color="text.secondary">Number of Connections: {nConnections} (Locked)</Typography>
                    <Slider
                        disabled
                        value={nConnections}
                        onChange={(_, val) => setNConnections(val as number)}
                        min={2}
                        max={6}
                        step={1}
                        marks
                        valueLabelDisplay="auto"
                    />
                </Box>
                <Box sx={{ mt: 2 }}>
                    <Typography gutterBottom color="text.secondary">Entries per Connection: {nEntries} (Locked)</Typography>
                    <Slider
                        disabled
                        value={nEntries}
                        onChange={(_, val) => setNEntries(val as number)}
                        min={3}
                        max={6}
                        step={1}
                        marks
                        valueLabelDisplay="auto"
                    />
                </Box>
                <Box sx={{ mt: 2 }}>
                    <Typography gutterBottom color="text.secondary">Max Mistakes: {maxMistakes} (Locked)</Typography>
                    <Slider
                        disabled
                        value={maxMistakes}
                        onChange={(_, val) => setMaxMistakes(val as number)}
                        min={1}
                        max={10}
                        step={1}
                        marks
                        valueLabelDisplay="auto"
                    />
                </Box>
                <Box sx={{ mt: 2 }}>
                    <Typography gutterBottom>Thinking Level</Typography>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        <Button
                            variant={thinkingLevel === 'LOW' ? 'contained' : 'outlined'}
                            onClick={() => setThinkingLevel('LOW')}
                            size="small"
                        >
                            Low
                        </Button>
                        <Button
                            variant={thinkingLevel === 'MEDIUM' ? 'contained' : 'outlined'}
                            onClick={() => setThinkingLevel('MEDIUM')}
                            size="small"
                        >
                            Medium
                        </Button>
                        <Button
                            variant={thinkingLevel === 'HIGH' ? 'contained' : 'outlined'}
                            onClick={() => setThinkingLevel('HIGH')}
                            size="small"
                        >
                            High
                        </Button>
                        {allowsXHigh && (
                            <Button
                                variant={thinkingLevel === 'XHIGH' ? 'contained' : 'outlined'}
                                onClick={() => setThinkingLevel('XHIGH')}
                                size="small"
                            >
                                Extra High
                            </Button>
                        )}
                    </Box>
                </Box>
                <Box sx={{ mt: 2 }}>
                    <Typography gutterBottom>Temperature: {temperature}</Typography>
                    <Slider
                        value={temperature}
                        onChange={(_, val) => setTemperature(val as number)}
                        min={0}
                        max={2}
                        step={0.1}
                        marks
                        valueLabelDisplay="auto"
                    />
                </Box>
                <Box sx={{ mt: 2.5, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                        <GoogleIcon sx={{ fontSize: 20, color: useGoogleSearch ? '#4285f4' : 'text.secondary' }} />
                        <Typography variant="body2">Use Google Search</Typography>
                    </Box>
                    <Switch
                        checked={useGoogleSearch}
                        onChange={(e: React.ChangeEvent<HTMLInputElement>) => setUseGoogleSearch(e.target.checked)}
                        color="primary"
                    />
                </Box>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>Close</Button>
            </DialogActions>
        </Dialog>
    );
};
interface BrowsableGame {
    timestamp: string;
    player_id: string;
    game_id: string;
    model_name: string;
    model_thinking_level: string;
    model_generation_temperature: number;
    max_creation_retries: number;
    n_connections: number;
    n_entries: number;
    max_mistakes: number;
    creation_tries: number;
    theme?: string | null;
    use_google_search?: boolean;
    progress: {
        started: boolean;
        completed: boolean;
        won: boolean;
        lost: boolean;
        mistakes: number;
        connections_found: number;
        turns: number;
    };
}

interface BrowsableGamesResponse {
    games: BrowsableGame[];
}

interface GameBrowserProps {
    onPlayGame: (gameId: string) => void;
}

const GameBrowserScreen = ({ onPlayGame }: GameBrowserProps) => {
    const [games, setGames] = useState<BrowsableGame[]>([]);
    const [loading, setLoading] = useState<boolean>(true);
    const [error, setError] = useState<string>('');

    const fetchGames = useCallback(async () => {
        setLoading(true);
        setError('');
        try {
            const response = await axios.get<BrowsableGamesResponse>(
                `${API_BASE_URL}/game/browse`,
                { withCredentials: true }
            );
            setGames(response.data.games || []);
        } catch (err: any) {
            console.error("Failed to fetch games:", err);
            setError("Failed to load games database.");
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        fetchGames();
    }, [fetchGames]);

    if (loading) {
        return (
            <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', py: 8 }}>
                <CircularProgress />
                <Typography sx={{ mt: 2 }} color="text.secondary">Browsing created games...</Typography>
            </Box>
        );
    }

    if (error) {
        return (
            <Box sx={{ p: 3, textAlign: 'center' }}>
                <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>
                <Button variant="outlined" onClick={fetchGames}>Retry</Button>
            </Box>
        );
    }

    if (games.length === 0) {
        return (
            <Box sx={{ p: 4, textAlign: 'center', bgcolor: 'background.paper', borderRadius: 3, border: '1px solid', borderColor: 'grey.800' }}>
                <Typography variant="h6" color="text.primary" sx={{ mb: 1 }}>No games created yet</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>Be the first to generate a Connections game by consulting the Game Master!</Typography>
            </Box>
        );
    }

    return (
        <Fade in={true} timeout={500}>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2.5, pb: 4 }}>
                <Typography variant="h6" sx={{ fontWeight: 'bold', display: 'flex', alignItems: 'center', gap: 1 }}>
                    <TrendingUpIcon sx={{ color: 'secondary.main' }} /> Game Archive
                </Typography>
                <Typography variant="body2" color="text.secondary">
                    Browse and play Connections puzzles created by the community.
                </Typography>

                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                    {games.map((g: BrowsableGame) => {
                        const creatorEmail = g.player_id || 'local-player';
                        let creatorDisplay = creatorEmail;
                        if (creatorEmail.includes('@')) {
                            creatorDisplay = creatorEmail.split('@')[0];
                        }

                        let statusChip = <Chip label="Not Started" variant="outlined" size="small" sx={{ borderColor: 'grey.700', color: 'grey.400' }} />;
                        if (g.progress.started) {
                            if (g.progress.completed) {
                                if (g.progress.won) {
                                    statusChip = <Chip label="Won" size="small" sx={{ bgcolor: '#4caf50', color: '#fff', fontWeight: 'bold' }} />;
                                } else {
                                    statusChip = <Chip label="Lost" size="small" sx={{ bgcolor: '#f44336', color: '#fff', fontWeight: 'bold' }} />;
                                }
                            } else {
                                statusChip = <Chip label={`In Progress (${g.progress.connections_found}/${g.n_connections})`} size="small" sx={{ bgcolor: '#ffb300', color: '#000', fontWeight: 'bold' }} />;
                            }
                        }

                        const triesText = g.creation_tries === 1 ? '1 Try' : `${g.creation_tries} Tries`;

                        let dateString = 'Recently';
                        if (g.timestamp) {
                            try {
                                const d = new Date(g.timestamp);
                                dateString = d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
                            } catch (e) { }
                        }

                        return (
                            <Card key={g.game_id} sx={{ bgcolor: 'background.paper', borderRadius: 3, border: '1px solid', borderColor: 'grey.800', transition: 'all 0.2s', '&:hover': { borderColor: 'primary.main', transform: 'translateY(-2px)' } }}>
                                <CardContent sx={{ p: 2.5, '&:last-child': { pb: 2.5 } }}>
                                    <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 2, mb: 1.5 }}>
                                        <Box>
                                            <Typography variant="subtitle1" sx={{ fontWeight: 'bold', lineHeight: 1.2 }}>
                                                Connections Puzzle
                                            </Typography>
                                            {g.theme && (
                                                <Typography variant="body2" sx={{ color: 'secondary.main', fontWeight: 'bold', mt: 0.5, fontStyle: 'italic' }}>
                                                    Theme: {g.theme}
                                                </Typography>
                                            )}
                                            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
                                                Created by <strong style={{ color: '#bb86fc' }}>{creatorDisplay}</strong> on {dateString}
                                            </Typography>
                                        </Box>
                                        {statusChip}
                                    </Box>

                                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                                        <Chip label={`${g.n_connections} Categories`} size="small" sx={{ bgcolor: '#2e2e2e', color: '#ccc', borderRadius: 1 }} />
                                        <Chip label={`${g.n_entries} Words Each`} size="small" sx={{ bgcolor: '#2e2e2e', color: '#ccc', borderRadius: 1 }} />
                                        <Chip label={`${triesText} to Generate`} size="small" sx={{ bgcolor: '#1b2a1a', color: '#4caf50', borderRadius: 1 }} />
                                    </Box>
                                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 2 }}>
                                        <Chip label={formatModelName(g.model_name)} size="small" sx={{ bgcolor: '#2a1a3a', color: '#b39ddb', borderRadius: 1 }} />
                                        <Chip label={`Thinking: ${formatThinkingLevel(g.model_thinking_level)}`} size="small" sx={{ bgcolor: '#2e1c3e', color: '#ce93d8', borderRadius: 1 }} />
                                        <Chip label={`Temp: ${g.model_generation_temperature}`} size="small" sx={{ bgcolor: '#1a2a1a', color: '#81c784', borderRadius: 1 }} />
                                        <Chip
                                            icon={<GoogleIcon sx={{ fontSize: '0.85rem !important', color: (g.use_google_search ?? false) ? '#4285f4 !important' : 'inherit' }} />}
                                            label={(g.use_google_search ?? false) ? 'Search: On' : 'Search: Off'}
                                            size="small"
                                            sx={{
                                                bgcolor: (g.use_google_search ?? false) ? '#1a233a' : '#222222',
                                                color: (g.use_google_search ?? false) ? '#90caf9' : 'grey.500',
                                                borderRadius: 1
                                            }}
                                        />
                                    </Box>

                                    {g.progress.started && !g.progress.completed && (
                                        <Box sx={{ mb: 2.5 }}>
                                            <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.5 }}>
                                                <Typography variant="caption" color="text.secondary">Progress ({g.progress.connections_found}/{g.n_connections} found)</Typography>
                                                <Typography variant="caption" color="text.secondary">{g.progress.mistakes} mistakes</Typography>
                                            </Box>
                                            <LinearProgress variant="determinate" value={(g.progress.connections_found / g.n_connections) * 100} color="warning" sx={{ height: 6, borderRadius: 3 }} />
                                        </Box>
                                    )}

                                    <Box sx={{ display: 'flex', justifyContent: 'flex-end' }}>
                                        <Button
                                            variant={g.progress.completed ? "outlined" : "contained"}
                                            color={g.progress.completed ? "inherit" : "primary"}
                                            onClick={() => onPlayGame(g.game_id)}
                                            size="small"
                                            sx={{ fontWeight: 'bold', borderRadius: 1.5 }}
                                        >
                                            {g.progress.completed ? "Review Game" : g.progress.started ? "Resume Game" : "Play Game"}
                                        </Button>
                                    </Box>
                                </CardContent>
                            </Card>
                        );
                    })}
                </Box>
            </Box>
        </Fade>
    );
};
// --- Main App Component ---
function App() {
    const [gameState, setGameState] = useState<GameState | null>(null);
    const [fullGameSolution, setFullGameSolution] = useState<Game | null>(null);
    const [player, setPlayer] = useState<Player | null>(null);
    const [activeTab, setActiveTab] = useState<'play' | 'stats' | 'browse'>('play');
    const [loading, setLoading] = useState<boolean>(false);
    const [loadingMessage, setLoadingMessage] = useState<string>('Starting...');
    const [loadingSubMessage, setLoadingSubMessage] = useState<string>('');
    const [error, setError] = useState<string>('');
    const [selectedWords, setSelectedWords] = useState<string[]>([]);
    const [shuffledWords, setShuffledWords] = useState<WordItem[]>([]);
    const [feedback, setFeedback] = useState<{ open: boolean; message: string }>({ open: false, message: '' });

    // Settings
    const [settingsOpen, setSettingsOpen] = useState(false);
    const [nConnections, setNConnections] = useState(4);
    const [nEntries, setNEntries] = useState(4);
    const [thinkingLevel, setThinkingLevel] = useState('LOW');
    const [maxMistakes, setMaxMistakes] = useState(4);
    const [modelName, setModelName] = useState('gemini-4-hydrogen');
    const [temperature, setTemperature] = useState(1);
    const [puzzleTheme, setPuzzleTheme] = useState('');
    const [useGoogleSearch, setUseGoogleSearch] = useState(true);

    const createWordItems = (words: string[]): WordItem[] => {
        return words.map((word, index) => ({
            id: `${word}-${index}-${Math.random().toString(36).substr(2, 9)}`,
            word
        }));
    };

    // Fetch player profile from IAP current endpoint
    const fetchPlayer = useCallback(async () => {
        try {
            const res = await axios.get<Player>(`${API_BASE_URL}/player/current`, {
                withCredentials: true
            });
            setPlayer(res.data);
        } catch (err) {
            console.error("Failed to fetch player profile:", err);
        }
    }, []);

    // Initial page load profile fetch
    useEffect(() => {
        fetchPlayer();
    }, [fetchPlayer]);

    // Handle new game generation
    const handleNewGame = useCallback(async () => {
        setLoading(true);
        setLoadingMessage('Initializing...');
        setLoadingSubMessage('');
        setError('');
        setGameState(null);
        setFullGameSolution(null);
        setSelectedWords([]);

        try {
            const response = await fetch(`${API_BASE_URL}/game/create`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'include',
                body: JSON.stringify({
                    player_id: player?.player_id || 'local-player',
                    model_name: modelName,
                    model_thinking_level: thinkingLevel,
                    model_generation_temperature: temperature,
                    n_connections: nConnections,
                    n_entries: nEntries,
                    max_mistakes: maxMistakes,
                    theme: puzzleTheme || undefined,
                    use_google_search: useGoogleSearch
                })
            });

            if (!response.ok) {
                throw new Error(`Server error: ${response.status}`);
            }

            const reader = response.body?.getReader();
            if (!reader) throw new Error("Failed to read response stream");

            const decoder = new TextDecoder();
            let buffer = '';

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n\n');
                buffer = lines.pop() || '';

                for (const line of lines) {
                    if (!line.trim()) continue;
                    let event: GameGenerationEvent;
                    try {
                        event = JSON.parse(line);
                    } catch (e) {
                        console.error("Error parsing SSE event:", e);
                        continue;
                    }
                    if (event.type === 'status') {
                        if (event.message === 'Thinking...') {
                            setLoadingSubMessage(event.message);
                        } else {
                            setLoadingMessage(event.message || 'Loading...');
                            setLoadingSubMessage('');
                        }
                    } else if (event.type === 'retry') {
                        setLoadingMessage(event.message || 'Retrying...');
                        setLoadingSubMessage('');
                    } else if (event.type === 'result' && event.data) {
                        const game = event.data;
                        const startResponse = await axios.post<GameState>(
                            `${API_BASE_URL}/session/get`,
                            {
                                game_id: game.game_id,
                                player_id: player?.player_id || 'local-player'
                            },
                            { withCredentials: true }
                        );
                        setGameState(startResponse.data);
                        setShuffledWords(createWordItems(startResponse.data.remaining_entries).sort(() => Math.random() - 0.5));
                        fetchPlayer(); // Refresh player stats to reflect new game creation!
                    } else if (event.type === 'error') {
                        throw new Error(event.message || 'Unknown error during generation');
                    }
                }
            }

        } catch (err: any) {
            setError(err.message || 'An unexpected error occurred.');
            console.error("Failed to start new game:", err);
        } finally {
            setLoading(false);
        }
    }, [nConnections, nEntries, thinkingLevel, maxMistakes, modelName, temperature, player?.player_id, fetchPlayer, puzzleTheme, useGoogleSearch]);

    const handlePlayGame = useCallback(async (gameId: string) => {
        setLoading(true);
        setLoadingMessage('Loading game...');
        setLoadingSubMessage('');
        setError('');
        setGameState(null);
        setFullGameSolution(null);
        setSelectedWords([]);

        try {
            const startResponse = await axios.post<GameState>(
                `${API_BASE_URL}/session/get`,
                {
                    game_id: gameId,
                    player_id: player?.player_id || 'local-player'
                },
                { withCredentials: true }
            );
            setGameState(startResponse.data);
            setShuffledWords(createWordItems(startResponse.data.remaining_entries).sort(() => Math.random() - 0.5));
            setActiveTab('play');
        } catch (err: any) {
            setError(err.message || 'Failed to load game');
            console.error("Failed to load game from browser:", err);
        } finally {
            setLoading(false);
        }
    }, [player?.player_id]);

    // Fetch the full solution when the game ends
    useEffect(() => {
        if ((gameState?.lost || gameState?.won) && !fullGameSolution) {
            const fetchSolution = async () => {
                try {
                    const response = await axios.post<Game>(
                        `${API_BASE_URL}/game/fetch`,
                        { game_id: gameState.game_id },
                        { withCredentials: true }
                    );
                    setFullGameSolution(response.data);
                    fetchPlayer(); // Refresh player records
                } catch (err) {
                    console.error("Failed to fetch game solution:", err);
                }
            };
            fetchSolution();
        }
    }, [gameState?.lost, gameState?.won, fullGameSolution, gameState?.game_id, fetchPlayer]);

    const handleWordClick = (id: string) => {
        if (gameState?.won || gameState?.lost) return;
        const newSelectedWords = selectedWords.includes(id)
            ? selectedWords.filter((w) => w !== id)
            : [...selectedWords, id];
        if (newSelectedWords.length <= nEntries) {
            setSelectedWords(newSelectedWords);
        }
    };

    const handleShuffle = () => {
        setShuffledWords(prev => [...prev].sort(() => Math.random() - 0.5));
    };

    const handleSubmit = async () => {
        if (selectedWords.length !== nEntries || !gameState) return;
        setLoading(true);
        try {
            const guessWords = selectedWords.map(id => shuffledWords.find(w => w.id === id)?.word || '');
            const response = await axios.post<GameState>(
                `${API_BASE_URL}/session/submit`,
                {
                    player_id: player?.player_id || 'local-player',
                    game_id: gameState.game_id,
                    entries: guessWords,
                },
                { withCredentials: true }
            );

            const newGameState = response.data;
            const isMatch = newGameState.remaining_entries.length < gameState.remaining_entries.length;

            if (isMatch) {
                setFeedback({ open: true, message: 'Correct!' });
                setGameState(newGameState);
                setShuffledWords(createWordItems(newGameState.remaining_entries).sort(() => Math.random() - 0.5));
                setSelectedWords([]);
                fetchPlayer(); // Refresh player stats to reflect correct guess
            } else {
                const isRepeat = gameState.false_connections?.some(fc =>
                    fc.entries.length === guessWords.length &&
                    fc.entries.every(e => guessWords.includes(e))
                ) || false;

                const matchingFalseConn = newGameState.false_connections?.find(fc =>
                    fc.entries.length === guessWords.length &&
                    fc.entries.every(e => guessWords.includes(e))
                );
                const isOneAway = matchingFalseConn?.one_away || false;

                setGameState(newGameState);

                if (isRepeat) {
                    const msg = isOneAway ? 'Already tried that group! (One away...)' : 'Already tried that group!';
                    setFeedback({ open: true, message: msg });
                } else if (isOneAway) {
                    setFeedback({ open: true, message: 'One away...' });
                } else {
                    setFeedback({ open: true, message: 'Incorrect' });
                }
            }
        } catch (err: any) {
            if (axios.isAxiosError(err)) {
                setError(err.response?.data?.detail || 'Failed to submit guess.');
            } else {
                setError('An unexpected error occurred.');
            }
            console.error("Submission failed:", err);
        } finally {
            setLoading(false);
        }
    };

    const MistakesTracker = () => {
        if (!gameState) return null;
        const total = gameState.max_mistakes;
        const made = gameState.mistakes;
        return (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
                <Typography>Mistakes remaining:</Typography>
                {[...Array(total)].map((_, i) => (
                    <Box
                        key={i}
                        sx={{
                            width: 18,
                            height: 18,
                            borderRadius: '50%',
                            backgroundColor: i < total - made ? 'primary.main' : 'grey.700',
                            transition: 'background-color 0.3s'
                        }}
                    />
                ))}
            </Box>
        );
    };

    const renderGameContent = () => {
        if (loading && !gameState && !error) {
            return (
                <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', p: 5, gap: 2 }}>
                    <CircularProgress />
                    <Typography>{loadingMessage}</Typography>
                    {loadingSubMessage && (
                        <Typography variant="body2" color="text.secondary" sx={{ fontStyle: 'italic' }}>
                            {loadingSubMessage}
                        </Typography>
                    )}
                </Box>
            );
        }
        if (error) {
            return <Alert severity="error" action={<Button onClick={handleNewGame}>Try Again</Button>}>{error}</Alert>;
        }
        if (!gameState) {
            return (
                <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', py: 6, gap: 2 }}>
                    <Typography variant="h5" sx={{ fontWeight: 'bold' }}>Welcome to Connections!</Typography>
                    <Typography variant="body1" color="text.secondary" align="center" sx={{ maxWidth: 300 }}>
                        Group words that share a common thread.
                    </Typography>
                    <Box sx={{ width: '100%', maxWidth: 320, mt: 2 }}>
                        <TextField
                            fullWidth
                            label="Puzzle Theme (Optional)"
                            placeholder="e.g. Space Exploration, Cooking, Retro"
                            value={puzzleTheme}
                            onChange={(e: any) => setPuzzleTheme(e.target.value)}
                            variant="outlined"
                            size="medium"
                            helperText="Leave empty for a completely random generated puzzle"
                            sx={{
                                '& .MuiOutlinedInput-root': {
                                    borderRadius: 2,
                                }
                            }}
                        />
                    </Box>
                    <Box sx={{ display: 'flex', gap: 2, mt: 2, width: '100%', maxWidth: 320 }}>
                        <Button
                            fullWidth
                            variant="outlined"
                            size="large"
                            onClick={() => setActiveTab('browse')}
                            sx={{ py: 1.5, borderRadius: 2, fontWeight: 'bold' }}
                        >
                            Browse Archive
                        </Button>
                        <Button
                            fullWidth
                            variant="contained"
                            size="large"
                            onClick={handleNewGame}
                            sx={{ py: 1.5, borderRadius: 2, fontWeight: 'bold', boxShadow: '0px 4px 15px rgba(187, 134, 252, 0.4)' }}
                        >
                            Generate Game
                        </Button>
                    </Box>
                </Box>
            );
        }

        const foundConnections: TrueConnection[] = gameState.true_connections || [];

        if (gameState.won || gameState.lost) {
            return (
                <GameEndScreen
                    gameState={gameState}
                    fullGameSolution={fullGameSolution}
                    onPlayAgain={handleNewGame}
                    themeText={puzzleTheme}
                    setThemeText={setPuzzleTheme}
                    onExitGame={() => { setGameState(null); setFullGameSolution(null); }}
                />
            );
        }

        return (
            <>
                <Box sx={{
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    gap: 1.5,
                    mb: 3,
                    p: 2,
                    bgcolor: 'rgba(255, 255, 255, 0.02)',
                    borderRadius: 3,
                    border: '1px solid rgba(255, 255, 255, 0.08)',
                    boxShadow: '0 8px 32px 0 rgba(0, 0, 0, 0.2)',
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

                <Box sx={{ mb: 2 }}>
                    {foundConnections.map((conn: TrueConnection, index: number) => (
                        <SolvedConnection key={index} connection={conn} />
                    ))}
                </Box>

                <Grid container spacing={1}>
                    {shuffledWords.map((item) => (
                        <Grid size={{ xs: 12 / nEntries }} key={item.id}>
                            <WordCard
                                item={item}
                                onWordClick={() => handleWordClick(item.id)}
                                isSelected={selectedWords.includes(item.id)}
                            />
                        </Grid>
                    ))}
                </Grid>

                <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mt: 3, gap: 2, flexWrap: 'wrap' }}>
                    <MistakesTracker />
                    <Box sx={{ display: 'flex', gap: 1 }}>
                        <Button variant="outlined" color="error" onClick={() => { setGameState(null); setFullGameSolution(null); }}>Exit Game</Button>
                        <Button variant="outlined" onClick={handleShuffle}>Shuffle</Button>
                        <Button variant="outlined" onClick={() => setSelectedWords([])} disabled={selectedWords.length === 0}>Deselect All</Button>
                        <Button
                            variant="contained"
                            onClick={handleSubmit}
                            disabled={selectedWords.length !== nEntries || loading}
                        >
                            {loading ? <CircularProgress size={24} color="inherit" /> : 'Submit'}
                        </Button>
                    </Box>
                </Box>
            </>
        );
    };

    return (
        <ThemeProvider theme={theme}>
            <CssBaseline />
            <Container maxWidth="sm" sx={{ py: 2, position: 'relative' }}>
                <Box sx={{ position: 'absolute', top: 16, right: 16, display: 'flex', gap: 1 }}>
                    <IconButton onClick={() => setSettingsOpen(true)}>
                        <SettingsIcon />
                    </IconButton>
                </Box>
                <Typography variant="h3" align="center" sx={{ mb: 2 }}>Connections</Typography>

                {/* Modern Navigation Tabs */}
                <Box sx={{ borderBottom: 1, borderColor: 'divider', mb: 3 }}>
                    <Tabs value={activeTab} onChange={(_, val) => setActiveTab(val)} centered>
                        <Tab icon={<PlayArrowIcon />} label="Play Game" value="play" />
                        <Tab icon={<PersonIcon />} label="Player Profile" value="stats" />
                        <Tab icon={<TrendingUpIcon />} label="Game Archive" value="browse" />
                    </Tabs>
                </Box>

                {activeTab === 'play' && renderGameContent()}
                {activeTab === 'stats' && <PlayerStatsScreen player={player} />}
                {activeTab === 'browse' && <GameBrowserScreen onPlayGame={handlePlayGame} />}

                <SettingsDialog
                    open={settingsOpen}
                    onClose={() => setSettingsOpen(false)}
                    nConnections={nConnections}
                    setNConnections={setNConnections}
                    nEntries={nEntries}
                    setNEntries={setNEntries}
                    thinkingLevel={thinkingLevel}
                    setThinkingLevel={setThinkingLevel}
                    maxMistakes={maxMistakes}
                    setMaxMistakes={setMaxMistakes}
                    modelName={modelName}
                    setModelName={setModelName}
                    temperature={temperature}
                    setTemperature={setTemperature}
                    themeText={puzzleTheme}
                    setThemeText={setPuzzleTheme}
                    useGoogleSearch={useGoogleSearch}
                    setUseGoogleSearch={setUseGoogleSearch}
                />
                <Snackbar
                    open={feedback.open}
                    autoHideDuration={2000}
                    onClose={() => setFeedback({ ...feedback, open: false })}
                    message={feedback.message}
                    anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
                />
            </Container>
        </ThemeProvider>
    );
}

export default App;
