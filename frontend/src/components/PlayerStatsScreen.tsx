import React from 'react';
import {
    Avatar,
    Box,
    Card,
    CardContent,
    Chip,
    CircularProgress,
    Fade,
    Grid,
    LinearProgress,
    Typography,
} from '@mui/material';
import PersonIcon from '@mui/icons-material/Person';
import EmojiEventsIcon from '@mui/icons-material/EmojiEvents';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import BarChartIcon from '@mui/icons-material/BarChart';
import StarIcon from '@mui/icons-material/Star';
import QueryStatsIcon from '@mui/icons-material/QueryStats';
import { Player } from '../types';

interface PlayerStatsProps {
    player: Player | null;
}

export const PlayerStatsScreen: React.FC<PlayerStatsProps> = ({ player }) => {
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
                                    label={player.player_id === 'local-player' ? 'Local Developer' : 'Signed in with Google'}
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
