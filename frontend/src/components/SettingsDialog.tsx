import React, { useEffect } from 'react';
import {
    Box,
    Button,
    Dialog,
    DialogActions,
    DialogContent,
    DialogTitle,
    FormControl,
    InputLabel,
    MenuItem,
    Select,
    Slider,
    Switch,
    TextField,
    Typography,
} from '@mui/material';
import { GoogleIcon } from './GoogleIcon';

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

export const SettingsDialog: React.FC<SettingsDialogProps> = ({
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
                        onChange={(e: React.ChangeEvent<HTMLInputElement>) => setThemeText(e.target.value)}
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
                            onChange={(e) => setModelName(e.target.value as string)}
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
