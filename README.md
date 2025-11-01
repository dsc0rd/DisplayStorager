# Background Screen Recorder

Simple python script to run FFmpeg to capture your desktop into video files, somewhat configurable. Only records video, no audio. Uses h264_nvenc


Config looks like this:
```json
{
  "recording_dir": "folder_path", like "C:\\Videos\\"
  "segment_duration": 600, in seconds
  "max_segments": 24, amount of total segments (total duration = segment_duration * max_segments)
  "framerate": 30,
  "ffmpeg_path": "ffmpeg", path to ffmpeg executable
  "use_datetime_filenames": true,
  "inactivity_threshold": 300, how long to wait before pausing recording process (useful for periods of user inactivity, e.g. not being at the computer)
  "capture_method": "ddagrab" gdigrab for single monitor (targets primary monitor), ddagrab for dual monitor (can be expanded manually based on filters already present, should be straightforward)
}
```

Makes a log file at `{config.recording_dir}/screen_recorder.log`
Creates a tray icon, can be exited using its context menu. Also shows some info there
