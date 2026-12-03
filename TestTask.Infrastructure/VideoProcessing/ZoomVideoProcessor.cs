
using System.Globalization;
using TestTask.Core.Entities;

namespace TestTask.Infrastructure.VideoProcessing;

public class ZoomVideoProcessor
{
    private readonly FfmpegRunner _ffmpegRunner;
    private readonly ZoomFilterBuilder _filterBuilder;

    public ZoomVideoProcessor(
        FfmpegRunner ffmpegRunner,
        ZoomFilterBuilder filterBuilder)
    {
        _ffmpegRunner = ffmpegRunner;
        _filterBuilder = filterBuilder;
    }

    public async Task ProcessAsync(
        string inputPath,
        string outputPath,
        ZoomRecording recording,
        CancellationToken cancellationToken = default)
    {
        if (!File.Exists(inputPath))
            throw new FileNotFoundException("Исходное видео не найдено.", inputPath);

        if (recording.Events.Count == 0)
        {
            File.Copy(inputPath, outputPath, overwrite: true);
            return;
        }

        string filter = _filterBuilder.Build(recording);

        string arguments =
            $"-y -i \"{inputPath}\" " +
            $"-vf \"{filter}\" " +
            "-c:v libvpx-vp9 -crf 30 -b:v 0 " +
            "-c:a copy " +
            $"\"{outputPath}\"";

        await _ffmpegRunner.RunAsync(arguments, cancellationToken);
    }
}
