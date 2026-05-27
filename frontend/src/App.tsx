import { useState, useEffect, useCallback, useRef, useLayoutEffect } from 'react';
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
    Tabs,
    Tab,
    Card,
    CardContent,
    Avatar,
    Chip,
    LinearProgress,
} from '@mui/material';
import SettingsIcon from '@mui/icons-material/Settings';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import PersonIcon from '@mui/icons-material/Person';
import EmojiEventsIcon from '@mui/icons-material/EmojiEvents';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import BarChartIcon from '@mui/icons-material/BarChart';
import StarIcon from '@mui/icons-material/Star';
import QueryStatsIcon from '@mui/icons-material/QueryStats';

// --- Configuration ---
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://10.0.0.119:8000';

// --- TypeScript Type Definitions ---
interface TrueConnection {
    difficulty: string;
    description: string;
    entries: string[];
}

interface Game {
    player_id: string;
    game_id: string;
    max_creation_retries: number;
    n_connections: number;
    n_entries: number;
    max_mistakes: number;
    true_connections: TrueConnection[];
    creation_tries: number;
}

interface FalseConnection {
    entries: string[];
    one_away: boolean;
}

interface GameState {
    player_id: string;
    game_id: string;
    max_creation_retries: number;
    n_connections: number;
    n_entries: number;
    max_mistakes: number;
    mistakes: number;
    won: boolean;
    lost: boolean;
    remaining_entries: string[];
    turn_count: number;
    true_connections: TrueConnection[];
    false_connections: FalseConnection[];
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

const GameEndScreen: React.FC<{
    gameState: GameState;
    fullGameSolution: Game | null;
    onPlayAgain: () => void;
}> = ({ gameState, fullGameSolution, onPlayAgain }: {
    gameState: GameState;
    fullGameSolution: Game | null;
    onPlayAgain: () => void;
}) => {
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
                <Box sx={{ my: 2 }}>
                    {!fullGameSolution && <CircularProgress sx={{ mb: 2 }} />}
                    {revealedConnections.map((conn, index: number) => (
                        <SolvedConnection key={index} connection={conn} />
                    ))}
                </Box>
                <Button variant="contained" color="primary" size="large" sx={{ mt: 2 }} onClick={onPlayAgain}>Play Again</Button>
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
                                { label: 'Repeat Guesses', value: player.repeat_submissions, color: '#2196f3' }
                            ].map((item, idx) => {
                                const maxVal = Math.max(
                                    player.correct_submissions || 0,
                                    player.one_away_submissions || 0,
                                    player.repeat_submissions || 0,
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
}

const SettingsDialog: React.FC<SettingsDialogProps> = ({
    open, onClose, nConnections, setNConnections, nEntries, setNEntries,
    thinkingLevel, setThinkingLevel, maxMistakes, setMaxMistakes,
    modelName, setModelName, temperature, setTemperature
}) => {
    const isPro = modelName === 'gemini-3.1-pro-preview';

    useEffect(() => {
        if (isPro) {
            if (thinkingLevel === 'MINIMAL') {
                setThinkingLevel('LOW');
            }
        }
    }, [modelName, thinkingLevel, setThinkingLevel, isPro]);

    return (
        <Dialog open={open} onClose={onClose}>
            <DialogTitle>Game Settings</DialogTitle>
            <DialogContent sx={{ width: 300 }}>
                <Box sx={{ mt: 1 }}>
                    <FormControl fullWidth>
                        <InputLabel>Model</InputLabel>
                        <Select
                            value={modelName}
                            label="Model"
                            onChange={(e) => setModelName(e.target.value)}
                        >
                            <MenuItem value="gemini-3.1-flash-lite">Gemini 3.1 Flash Lite</MenuItem>
                            <MenuItem value="gemini-3.5-flash">Gemini 3.5 Flash</MenuItem>
                            <MenuItem value="gemini-3.1-pro-preview">Gemini 3.1 Pro Preview</MenuItem>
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
                        {!isPro && (
                            <Button
                                variant={thinkingLevel === 'MINIMAL' ? 'contained' : 'outlined'}
                                onClick={() => setThinkingLevel('MINIMAL')}
                                size="small"
                            >
                                Minimal
                            </Button>
                        )}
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
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>Close</Button>
            </DialogActions>
        </Dialog>
    );
};

// --- Main App Component ---
function App() {
    const [gameState, setGameState] = useState<GameState | null>(null);
    const [fullGameSolution, setFullGameSolution] = useState<Game | null>(null);
    const [player, setPlayer] = useState<Player | null>(null);
    const [activeTab, setActiveTab] = useState<'play' | 'stats'>('play');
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
    const [thinkingLevel, setThinkingLevel] = useState('MINIMAL');
    const [maxMistakes, setMaxMistakes] = useState(4);
    const [modelName, setModelName] = useState('gemini-3.5-flash');
    const [temperature, setTemperature] = useState(1);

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
                    thinking_level: thinkingLevel,
                    temperature: temperature,
                    n_connections: nConnections,
                    n_entries: nEntries,
                    max_mistakes: maxMistakes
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
                    try {
                        const event: GameGenerationEvent = JSON.parse(line);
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
                    } catch (e) {
                        console.error("Error parsing SSE event:", e);
                    }
                }
            }

        } catch (err: any) {
            setError(err.message || 'An unexpected error occurred.');
            console.error("Failed to start new game:", err);
        } finally {
            setLoading(false);
        }
    }, [nConnections, nEntries, thinkingLevel, maxMistakes, modelName, temperature, player?.player_id, fetchPlayer]);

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
                <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', py: 8 }}>
                    <Typography variant="h5" gutterBottom>Welcome to Connections!</Typography>
                    <Typography variant="body1" color="text.secondary" gutterBottom>
                        Group words that share a common thread.
                    </Typography>
                    <Button
                        variant="contained"
                        size="large"
                        onClick={handleNewGame}
                        sx={{ mt: 2, px: 4, py: 1.5, fontSize: '1.2rem' }}
                    >
                        Start Game
                    </Button>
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
                />
            );
        }

        return (
            <>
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
                    </Tabs>
                </Box>

                {activeTab === 'play' ? (
                    renderGameContent()
                ) : (
                    <PlayerStatsScreen player={player} />
                )}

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
