// In frontend/src/App.tsx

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
} from '@mui/material';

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
interface WordCardProps {
  word: string;
  onWordClick: () => void;
  isSelected: boolean;
}
interface SolvedConnectionProps {
  connection: Connection;
}

// --- React Components ---
const WordCard: React.FC<WordCardProps> = ({ word, onWordClick, isSelected }) => {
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
    }, [word]);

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
                {word}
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
        {!fullGameSolution && <CircularProgress sx={{mb: 2}}/>}
        {revealedConnections.map((conn, index) => (
          <SolvedConnection key={index} connection={conn} />
        ))}
      </Box>
      <Button variant="contained" color="primary" size="large" onClick={onPlayAgain}>Play Again</Button>
    </Box>
  );
};

// --- Main App Component ---
function App() {
  const [gameState, setGameState] = useState<GameState | null>(null);
  const [fullGameSolution, setFullGameSolution] = useState<Game | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string>('');
  const [selectedWords, setSelectedWords] = useState<string[]>([]);
  const [shuffledWords, setShuffledWords] = useState<string[]>([]);
  const [feedback, setFeedback] = useState<{ open: boolean; message: string }>({ open: false, message: '' });

  const handleNewGame = useCallback(async () => {
    setLoading(true);
    setError('');
    setGameState(null);
    setFullGameSolution(null);
    setSelectedWords([]);
    try {
      const genResponse = await axios.post<Game>(`${API_BASE_URL}/game/generate`);
      const { game_id } = genResponse.data;
      const startResponse = await axios.post<GameState>(`${API_BASE_URL}/game/state/start`, { game_id });
      setGameState(startResponse.data);
      setShuffledWords([...startResponse.data.remaining_entries].sort(() => Math.random() - 0.5));
    } catch (err) {
        if (axios.isAxiosError(err)) {
            if (!err.response) {
                setError('Network Error: Could not connect to the game server. Please ensure the server is running and accessible.');
            } else if (err.response.status >= 500) {
                setError(`Server Error (${err.response.status}): The game server encountered a problem. Please check the server logs for details.`);
            } else {
                setError(err.response.data?.detail || `An error occurred while starting the game (${err.response.status}).`);
            }
        } else {
            setError('An unexpected error occurred.');
        }
        console.error("Failed to start new game:", err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    handleNewGame();
  }, [handleNewGame]);

  useEffect(() => {
    if ((gameState?.lost || gameState?.won) && !fullGameSolution) {
      const fetchSolution = async () => {
        try {
          const response = await axios.post<Game>(`${API_BASE_URL}/game/fetch`, { game_id: gameState.game_id });
          setFullGameSolution(response.data);
        } catch (err) {
          console.error("Failed to fetch game solution:", err);
        }
      };
      fetchSolution();
    }
  }, [gameState, fullGameSolution]);
  
  const handleWordClick = (word: string) => {
    if (gameState?.won || gameState?.lost) return;
    const newSelectedWords = selectedWords.includes(word)
      ? selectedWords.filter((w) => w !== word)
      : [...selectedWords, word];
    if (newSelectedWords.length <= 4) {
      setSelectedWords(newSelectedWords);
    }
  };

  const handleShuffle = () => {
    if (gameState?.remaining_entries) {
      setShuffledWords([...gameState.remaining_entries].sort(() => Math.random() - 0.5));
    }
  };

  const handleSubmit = async () => {
    if (selectedWords.length !== 4 || !gameState) return;
    setLoading(true);
    try {
      const response = await axios.post<SubmissionResponse>(`${API_BASE_URL}/game/state/submit`, {
        game_state_id: gameState.game_state_id,
        connection: selectedWords,
      });

      const { match, one_away, repeat, game_state: newGameState } = response.data;
      
      setGameState(newGameState);
      if (match) {
        setFeedback({ open: true, message: 'Correct!' });
        setShuffledWords([...newGameState.remaining_entries].sort(() => Math.random() - 0.5));
        setSelectedWords([]);
      } else if (repeat) {
        setFeedback({ open: true, message: 'Already tried that group!' });
      } else if (one_away) {
        setFeedback({ open: true, message: 'One away...' });
      } else {
         setFeedback({ open: true, message: 'Incorrect' });
      }
    } catch (err) {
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
      return <Box sx={{ display: 'flex', justifyContent: 'center', p: 5 }}><CircularProgress /></Box>;
    }
    if (error) {
      return <Alert severity="error" action={<Button onClick={handleNewGame}>Try Again</Button>}>{error}</Alert>;
    }
    if (!gameState) {
      return <Typography>No game active.</Typography>;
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
          {shuffledWords.map((word) => (
            <Grid item xs={3} key={word}>
              <WordCard 
                word={word}
                onWordClick={() => handleWordClick(word)}
                isSelected={selectedWords.includes(word)}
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
                    disabled={selectedWords.length !== 4 || loading}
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
      <Container maxWidth="sm" sx={{ py: 2 }}>
        <Typography variant="h3" align="center">Connections</Typography>
        {renderGameContent()}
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
