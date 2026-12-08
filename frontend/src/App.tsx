import React, { useState, useEffect, useCallback } from 'react';
import axios from 'axios';
import {
    Alert,
    Box,
    Button,
    Chip,
    CircularProgress,
    Container,
    CssBaseline,
    Grid,
    IconButton,
    Snackbar,
    Tab,
    Tabs,
    TextField,
    ThemeProvider,
    Typography,
    createTheme,
} from '@mui/material';
import SettingsIcon from '@mui/icons-material/Settings';
import LogoutIcon from '@mui/icons-material/Logout';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import PersonIcon from '@mui/icons-material/Person';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import {
    Game,
    GameGenerationEvent,
    GameState,
    Player,
    TrueConnection,
    WordItem,
} from './types';
import {
    API_BASE_URL,
    formatModelName,
    formatThinkingLevel,
} from './utils/formatting';
import { getCsrfToken, setupAxiosCsrf } from './utils/auth';
import { GoogleIcon } from './components/GoogleIcon';
import { WordCard } from './components/WordCard';
import { SolvedConnection } from './components/SolvedConnection';
import { GameEndScreen } from './components/GameEndScreen';
import { PlayerStatsScreen } from './components/PlayerStatsScreen';
import { SettingsDialog } from './components/SettingsDialog';
import { GameBrowserScreen } from './components/GameBrowserScreen';
import { LoginScreen } from './components/LoginScreen';

setupAxiosCsrf();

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

function App() {
    const [authChecked, setAuthChecked] = useState<boolean>(false);
    const [authRequired, setAuthRequired] = useState<boolean>(false);
    const [authenticated, setAuthenticated] = useState<boolean>(false);
    const [googleClientId, setGoogleClientId] = useState<string>('');
    const [authError, setAuthError] = useState<string>('');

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
            id: `${word}-${index}-${Math.random().toString(36).slice(2, 11)}`,
            word
        }));
    };

    const fetchPlayer = useCallback(async () => {
        try {
            const res = await axios.get<Player>(`${API_BASE_URL}/player/current`, {
                withCredentials: true
            });
            setPlayer(res.data);
        } catch (err) {
            if (axios.isAxiosError(err) && (err.response?.status === 401 || err.response?.status === 403)) {
                setAuthenticated(false);
                if (err.response.status === 403) {
                    setAuthError(err.response.data?.detail || 'Your account is not authorized.');
                }
            } else {
                console.error('Failed to fetch player profile:', err);
            }
        }
    }, []);

    useEffect(() => {
        const initAuth = async () => {
            try {
                const cfgRes = await axios.get<{ auth_required: boolean; google_client_id: string }>(
                    `${API_BASE_URL}/auth/config`,
                    { withCredentials: true }
                );
                setAuthRequired(cfgRes.data.auth_required);
                setGoogleClientId(cfgRes.data.google_client_id || '');

                if (!cfgRes.data.auth_required) {
                    setAuthenticated(true);
                    return;
                }

                try {
                    await axios.get(`${API_BASE_URL}/auth/me`, { withCredentials: true });
                    setAuthenticated(true);
                } catch (meErr) {
                    setAuthenticated(false);
                    if (axios.isAxiosError(meErr) && meErr.response?.status === 403) {
                        setAuthError(meErr.response.data?.detail || 'Your account is not authorized.');
                    }
                }
            } catch (err) {
                console.error('Failed to initialize authentication:', err);
                setAuthError('Unable to reach server. Please refresh.');
            } finally {
                setAuthChecked(true);
            }
        };
        initAuth();
    }, []);

    useEffect(() => {
        if (authChecked && authenticated) {
            fetchPlayer();
        }
    }, [authChecked, authenticated, fetchPlayer]);

    const handleLogout = async () => {
        try {
            await axios.post(`${API_BASE_URL}/auth/logout`, {}, { withCredentials: true });
        } catch (err) {
            console.error('Failed to sign out cleanly:', err);
        } finally {
            setGameState(null);
            setFullGameSolution(null);
            setPlayer(null);
            setAuthenticated(false);
            window.location.reload();
        }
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
            const csrfToken = getCsrfToken();
            const headers: Record<string, string> = { 'Content-Type': 'application/json' };
            if (csrfToken) {
                headers['X-CSRF-Token'] = csrfToken;
            }
            const response = await fetch(`${API_BASE_URL}/game/create`, {
                method: 'POST',
                headers,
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
            if (!reader) throw new Error('Failed to read response stream');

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
                        console.error('Error parsing SSE event:', e);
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
                        fetchPlayer();
                    } else if (event.type === 'error') {
                        throw new Error(event.message || 'Unknown error during generation');
                    }
                }
            }
        } catch (err: unknown) {
            const message = err instanceof Error ? err.message : 'An unexpected error occurred.';
            setError(message);
            console.error('Failed to start new game:', err);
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
        } catch (err: unknown) {
            const message = err instanceof Error ? err.message : 'Failed to load game';
            setError(message);
            console.error('Failed to load game from browser:', err);
        } finally {
            setLoading(false);
        }
    }, [player?.player_id]);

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
                    fetchPlayer();
                } catch (err) {
                    console.error('Failed to fetch game solution:', err);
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
        setShuffledWords((prev) => [...prev].sort(() => Math.random() - 0.5));
    };

    const handleSubmit = async () => {
        if (selectedWords.length !== nEntries || !gameState) return;
        setLoading(true);
        try {
            const guessWords = selectedWords.map((id) => shuffledWords.find((w) => w.id === id)?.word || '');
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
                fetchPlayer();
            } else {
                const isRepeat = gameState.false_connections?.some((fc) =>
                    fc.entries.length === guessWords.length &&
                    fc.entries.every((e) => guessWords.includes(e))
                ) || false;

                const matchingFalseConn = newGameState.false_connections?.find((fc) =>
                    fc.entries.length === guessWords.length &&
                    fc.entries.every((e) => guessWords.includes(e))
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
        } catch (err: unknown) {
            if (axios.isAxiosError(err)) {
                setError(err.response?.data?.detail || 'Failed to submit guess.');
            } else {
                setError('An unexpected error occurred.');
            }
            console.error('Submission failed:', err);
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
                            onChange={(e: React.ChangeEvent<HTMLInputElement>) => setPuzzleTheme(e.target.value)}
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
                {authChecked && authenticated && (
                    <Box sx={{ position: 'absolute', top: 16, right: 16, display: 'flex', gap: 0.5 }}>
                        <IconButton onClick={() => setSettingsOpen(true)} aria-label="Game Settings">
                            <SettingsIcon />
                        </IconButton>
                        {authRequired && (
                            <IconButton onClick={handleLogout} aria-label="Sign Out" title="Sign Out">
                                <LogoutIcon />
                            </IconButton>
                        )}
                    </Box>
                )}
                <Typography variant="h3" align="center" sx={{ mb: 2 }}>Connections</Typography>

                {!authChecked ? (
                    <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', py: 8, gap: 2 }}>
                        <CircularProgress />
                        <Typography color="text.secondary">Loading...</Typography>
                    </Box>
                ) : !authenticated ? (
                    <LoginScreen
                        googleClientId={googleClientId}
                        initialError={authError}
                        onAuthenticated={() => {
                            setAuthError('');
                            setAuthenticated(true);
                        }}
                    />
                ) : (
                    <>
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
                    </>
                )}
            </Container>
        </ThemeProvider>
    );
}

export default App;
