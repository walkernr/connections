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
} from '@mui/material';
import SettingsIcon from '@mui/icons-material/Settings';

// --- Configuration ---
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://10.0.0.119:8000';

// --- TypeScript Type Definitions ---
interface Connection {
    difficulty: string;
    description: string;
    entries: string[];
}
interface Game {
    game_id: string;
    n_connections: number;
    n_entries: number;
    max_mistakes: number;
    connections: Connection[];
}
interface GameState {
    game_state_id: string;
    game_id: string;
    n_connections: number;
    n_entries: number;
    max_mistakes: number;
    mistakes: number;
    won: boolean;
    lost: boolean;
    remaining_entries: string[];
    found_connections: Connection[];
    bad_submissions: string[][];
}
interface SubmissionResponse {
    over: boolean;
    invalid_length: boolean;
    invalid_entry: boolean;
    repeat: boolean;
    one_away: boolean;
    match: boolean;
    game_state: GameState;
    submission: string[];
    connection?: Connection;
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
    connection: Connection;
}

// --- React Components ---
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
                sx={{ p: 2, mb: 1, backgroundColor: colorStyle.background, color: colorStyle.text }}
            >
                <Typography variant="h6">{connection.description}</Typography>
                <Typography variant="body1">{connection.entries.join(', ')}</Typography>
            </Paper>
        </Fade>
    );
};

const GameEndScreen: React.FC<{
    gameState: GameState;
    fullGameSolution: Game | null;
    onPlayAgain: () => void;
}> = ({ gameState, fullGameSolution, onPlayAgain }) => {
    const [revealedConnections, setRevealedConnections] = useState<Connection[]>([]);

    useEffect(() => {
        if (!fullGameSolution) return;
        const foundDescriptions = new Set(gameState.found_connections.map(c => c.description));
        const unfoundConnections = fullGameSolution.connections.filter(c => !foundDescriptions.has(c.description));
        const difficultyOrder: Record<string, number> = { straightforward: 1, challenging: 2, subtle: 3, tricky: 4 };
        const sortedUnfound = unfoundConnections.sort((a, b) =>
            (difficultyOrder[a.difficulty.toLowerCase()] || 5) - (difficultyOrder[b.difficulty.toLowerCase()] || 5)
        );
        const finalSolutionOrder = [...gameState.found_connections, ...sortedUnfound];
        let delay = 0;
        finalSolutionOrder.forEach((conn, index) => {
            const isFound = index < gameState.found_connections.length;
            delay += isFound ? 200 : 1200;
            setTimeout(() => {
                setRevealedConnections(prev => [...prev, conn]);
            }, delay);
        });
    }, [fullGameSolution, gameState.found_connections]);

    return (
        <Box sx={{ textAlign: 'center', py: 4 }}>
            <Typography variant="h4" gutterBottom>{gameState.won ? "Congratulations!" : "Next time!"}</Typography>
            <Box sx={{ my: 2 }}>
                {!fullGameSolution && <CircularProgress sx={{ mb: 2 }} />}
                {revealedConnections.map((conn, index) => (
                    <SolvedConnection key={index} connection={conn} />
                ))}
            </Box>
            <Button variant="contained" color="primary" size="large" onClick={onPlayAgain}>Play Again</Button>
        </Box>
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

    // Reset thinking level if switching models and current level is invalid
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
                    <Typography gutterBottom>Number of Connections: {nConnections}</Typography>
                    <Slider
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
                    <Typography gutterBottom>Entries per Connection: {nEntries}</Typography>
                    <Slider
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
                    <Typography gutterBottom>Max Mistakes: {maxMistakes}</Typography>
                    <Slider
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

    const handleNewGame = useCallback(async () => {
        setLoading(true);
        setLoadingMessage('Initializing...');
        setLoadingSubMessage('');
        setError('');
        setGameState(null);
        setFullGameSolution(null);
        setSelectedWords([]);

        try {
            const response = await fetch(`${API_BASE_URL}/game/generate`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'include',
                body: JSON.stringify({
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
                        } else if (event.type === 'result' && event.data) {
                            const game = event.data;
                            const startResponse = await axios.post<GameState>(
                                `${API_BASE_URL}/game/state/start`,
                                { game_id: game.game_id },
                                { withCredentials: true }
                            );
                            setGameState(startResponse.data);
                            setShuffledWords(createWordItems(startResponse.data.remaining_entries).sort(() => Math.random() - 0.5));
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
    }, [nConnections, nEntries, thinkingLevel, maxMistakes, modelName, temperature]);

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
                } catch (err) {
                    console.error("Failed to fetch game solution:", err);
                }
            };
            fetchSolution();
        }
    }, [gameState, fullGameSolution]);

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
            const response = await axios.post<SubmissionResponse>(
                `${API_BASE_URL}/game/state/submit`,
                {
                    game_state_id: gameState.game_state_id,
                    connection: selectedWords.map(id => shuffledWords.find(w => w.id === id)?.word || ''),
                },
                { withCredentials: true }
            );

            const { match, one_away, repeat, game_state: newGameState } = response.data;

            setGameState(newGameState);
            if (match) {
                setFeedback({ open: true, message: 'Correct!' });
                setShuffledWords(createWordItems(newGameState.remaining_entries).sort(() => Math.random() - 0.5));
                setSelectedWords([]);
            } else if (repeat) {
                const msg = one_away ? 'Already tried that group! (One away...)' : 'Already tried that group!';
                setFeedback({ open: true, message: msg });
            } else if (one_away) {
                setFeedback({ open: true, message: 'One away...' });
            } else {
                setFeedback({ open: true, message: 'Incorrect' });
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
                    {gameState.found_connections.map((conn, index) => (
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
                <Box sx={{ position: 'absolute', top: 16, right: 16 }}>
                    <IconButton onClick={() => setSettingsOpen(true)}>
                        <SettingsIcon />
                    </IconButton>
                </Box>
                <Typography variant="h3" align="center">Connections</Typography>
                {renderGameContent()}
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
