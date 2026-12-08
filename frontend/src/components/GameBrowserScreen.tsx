import React, { useState, useEffect, useCallback, useMemo } from 'react';
import axios from 'axios';
import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    Chip,
    CircularProgress,
    Fade,
    FormControl,
    IconButton,
    InputAdornment,
    InputLabel,
    LinearProgress,
    MenuItem,
    Select,
    TextField,
    Typography,
} from '@mui/material';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import SearchIcon from '@mui/icons-material/Search';
import ClearIcon from '@mui/icons-material/Clear';
import { BrowsableGame, BrowsableGamesResponse } from '../types';
import { API_BASE_URL, formatModelName, formatThinkingLevel } from '../utils/formatting';
import { GoogleIcon } from './GoogleIcon';

type StatusFilter = 'all' | 'unplayed' | 'in_progress' | 'won' | 'lost';

interface GameBrowserProps {
    onPlayGame: (gameId: string) => void;
}

const PAGE_SIZE = 20;

export const GameBrowserScreen: React.FC<GameBrowserProps> = ({ onPlayGame }) => {
    const [games, setGames] = useState<BrowsableGame[]>([]);
    const [loading, setLoading] = useState<boolean>(true);
    const [loadingMore, setLoadingMore] = useState<boolean>(false);
    const [error, setError] = useState<string>('');
    const [loadMoreError, setLoadMoreError] = useState<string>('');
    const [nextCursor, setNextCursor] = useState<string | null>(null);
    const [hasMore, setHasMore] = useState<boolean>(false);
    const [searchQuery, setSearchQuery] = useState<string>('');
    const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
    const [modelFilter, setModelFilter] = useState<string>('all');

    const fetchGames = useCallback(async () => {
        setLoading(true);
        setError('');
        setLoadMoreError('');
        try {
            const response = await axios.get<BrowsableGamesResponse>(
                `${API_BASE_URL}/game/browse`,
                {
                    params: { limit: PAGE_SIZE },
                    withCredentials: true,
                }
            );
            setGames(response.data.games || []);
            setNextCursor(response.data.next_cursor ?? null);
            setHasMore(Boolean(response.data.has_more && response.data.next_cursor));
        } catch (err) {
            console.error('Failed to fetch games:', err);
            setError('Failed to load games database.');
        } finally {
            setLoading(false);
        }
    }, []);

    const handleLoadMore = useCallback(async () => {
        if (!nextCursor || loadingMore) return;
        setLoadingMore(true);
        setLoadMoreError('');
        try {
            const response = await axios.get<BrowsableGamesResponse>(
                `${API_BASE_URL}/game/browse`,
                {
                    params: { limit: PAGE_SIZE, cursor: nextCursor },
                    withCredentials: true,
                }
            );
            const incoming = response.data.games || [];
            setGames((prev) => {
                const seen = new Set(prev.map((g) => g.game_id));
                const deduped = incoming.filter((g) => !seen.has(g.game_id));
                return [...prev, ...deduped];
            });
            setNextCursor(response.data.next_cursor ?? null);
            setHasMore(Boolean(response.data.has_more && response.data.next_cursor));
        } catch (err) {
            console.error('Failed to load more games:', err);
            setLoadMoreError('Failed to load more puzzles. Please try again.');
        } finally {
            setLoadingMore(false);
        }
    }, [nextCursor, loadingMore]);

    useEffect(() => {
        fetchGames();
    }, [fetchGames]);

    const availableModels = useMemo(() => {
        const seen = new Set<string>();
        const list: string[] = [];
        for (const g of games) {
            if (g.model_name && !seen.has(g.model_name)) {
                seen.add(g.model_name);
                list.push(g.model_name);
            }
        }
        return list;
    }, [games]);

    const filteredGames = useMemo(() => {
        const q = searchQuery.trim().toLowerCase();
        return games.filter((g) => {
            if (statusFilter === 'unplayed' && g.progress.started) return false;
            if (statusFilter === 'in_progress' && (!g.progress.started || g.progress.completed)) return false;
            if (statusFilter === 'won' && !g.progress.won) return false;
            if (statusFilter === 'lost' && !g.progress.lost) return false;

            if (modelFilter !== 'all' && g.model_name !== modelFilter) return false;

            if (q) {
                const themeMatch = (g.theme || '').toLowerCase().includes(q);
                const creatorMatch = (g.player_id || '').toLowerCase().includes(q);
                const modelMatch = formatModelName(g.model_name).toLowerCase().includes(q);
                if (!themeMatch && !creatorMatch && !modelMatch) return false;
            }

            return true;
        });
    }, [games, searchQuery, statusFilter, modelFilter]);

    const hasActiveFilters = searchQuery.trim() !== '' || statusFilter !== 'all' || modelFilter !== 'all';

    const clearFilters = () => {
        setSearchQuery('');
        setStatusFilter('all');
        setModelFilter('all');
    };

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

    const statusOptions: { value: StatusFilter; label: string }[] = [
        { value: 'all', label: 'All' },
        { value: 'unplayed', label: 'Unplayed' },
        { value: 'in_progress', label: 'In Progress' },
        { value: 'won', label: 'Won' },
        { value: 'lost', label: 'Lost' },
    ];

    return (
        <Fade in={true} timeout={500}>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2.5, pb: 4 }}>
                <Box>
                    <Typography variant="h6" sx={{ fontWeight: 'bold', display: 'flex', alignItems: 'center', gap: 1 }}>
                        <TrendingUpIcon sx={{ color: 'secondary.main' }} /> Game Archive
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                        Browse and play Connections puzzles created by the community.
                    </Typography>
                </Box>

                {/* Filter Controls */}
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, p: 2, bgcolor: 'background.paper', borderRadius: 3, border: '1px solid', borderColor: 'grey.800' }}>
                    <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                        <TextField
                            size="small"
                            placeholder="Search theme, creator, or model..."
                            value={searchQuery}
                            onChange={(e: React.ChangeEvent<HTMLInputElement>) => setSearchQuery(e.target.value)}
                            sx={{ flexGrow: 1, minWidth: 180 }}
                            slotProps={{
                                input: {
                                    startAdornment: (
                                        <InputAdornment position="start">
                                            <SearchIcon fontSize="small" color="action" />
                                        </InputAdornment>
                                    ),
                                    endAdornment: searchQuery ? (
                                        <InputAdornment position="end">
                                            <IconButton size="small" onClick={() => setSearchQuery('')} aria-label="Clear search">
                                                <ClearIcon fontSize="small" />
                                            </IconButton>
                                        </InputAdornment>
                                    ) : null,
                                },
                            }}
                        />
                        <FormControl size="small" sx={{ minWidth: 165 }}>
                            <InputLabel>Model</InputLabel>
                            <Select
                                value={modelFilter}
                                label="Model"
                                onChange={(e) => setModelFilter(e.target.value as string)}
                            >
                                <MenuItem value="all">All Models</MenuItem>
                                {availableModels.map((m) => (
                                    <MenuItem key={m} value={m}>{formatModelName(m)}</MenuItem>
                                ))}
                            </Select>
                        </FormControl>
                    </Box>

                    <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
                        <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap' }}>
                            {statusOptions.map((opt) => (
                                <Chip
                                    key={opt.value}
                                    label={opt.label}
                                    size="small"
                                    clickable
                                    color={statusFilter === opt.value ? 'primary' : 'default'}
                                    variant={statusFilter === opt.value ? 'filled' : 'outlined'}
                                    onClick={() => setStatusFilter(opt.value)}
                                />
                            ))}
                        </Box>
                        <Typography variant="caption" color="text.secondary">
                            {filteredGames.length} / {games.length} loaded{hasMore ? '+' : ''}
                        </Typography>
                    </Box>
                </Box>

                {filteredGames.length === 0 ? (
                    <Box sx={{ p: 4, textAlign: 'center', bgcolor: 'background.paper', borderRadius: 3, border: '1px solid', borderColor: 'grey.800' }}>
                        <Typography variant="subtitle1" sx={{ mb: 1 }}>No loaded puzzles match your filters</Typography>
                        <Box sx={{ display: 'flex', gap: 1.5, justifyContent: 'center', flexWrap: 'wrap' }}>
                            {hasActiveFilters && (
                                <Button variant="outlined" size="small" onClick={clearFilters}>
                                    Clear Filters
                                </Button>
                            )}
                            {hasMore && (
                                <Button
                                    variant="contained"
                                    size="small"
                                    onClick={handleLoadMore}
                                    disabled={loadingMore}
                                >
                                    {loadingMore ? 'Loading...' : 'Load More Puzzles'}
                                </Button>
                            )}
                        </Box>
                    </Box>
                ) : (
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                        {filteredGames.map((g: BrowsableGame) => {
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
                                } catch {
                                    // keep fallback
                                }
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
                                                variant={g.progress.completed ? 'outlined' : 'contained'}
                                                color={g.progress.completed ? 'inherit' : 'primary'}
                                                onClick={() => onPlayGame(g.game_id)}
                                                size="small"
                                                sx={{ fontWeight: 'bold', borderRadius: 1.5 }}
                                            >
                                                {g.progress.completed ? 'Review Game' : g.progress.started ? 'Resume Game' : 'Play Game'}
                                            </Button>
                                        </Box>
                                    </CardContent>
                                </Card>
                            );
                        })}
                        {loadMoreError && (
                            <Alert severity="error">{loadMoreError}</Alert>
                        )}
                        {hasMore && (
                            <Box sx={{ display: 'flex', justifyContent: 'center', pt: 1 }}>
                                <Button
                                    variant="outlined"
                                    onClick={handleLoadMore}
                                    disabled={loadingMore}
                                    startIcon={loadingMore ? <CircularProgress size={16} color="inherit" /> : undefined}
                                    sx={{ borderRadius: 2, fontWeight: 'bold', px: 3 }}
                                >
                                    {loadingMore ? 'Loading more puzzles...' : 'Load More Puzzles'}
                                </Button>
                            </Box>
                        )}
                    </Box>
                )}
            </Box>
        </Fade>
    );
};
