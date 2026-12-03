
namespace TestTask.Infrastructure.VideoProcessing;

public class ZoomProcessingService
{
    private readonly ZoomSidecarReader _sidecarReader;
    private readonly ZoomVideoProcessor _videoProcessor;

    public ZoomProcessingService(
        ZoomSidecarReader sidecarReader,
        ZoomVideoProcessor videoProcessor)
    {
        _sidecarReader = sidecarReader;
        _videoProcessor = videoProcessor;
    }

    public async Task<string> ProcessAsync(
        string inputPath,
        CancellationToken cancellationToken = default)
    {
        if (!File.Exists(inputPath))
            throw new FileNotFoundException("Видео не найдено.", inputPath);

        string sidecarPath = inputPath + ".zoom.json";

        string outputPath = Path.Combine(
            Path.GetDirectoryName(inputPath)!,
            Path.GetFileNameWithoutExtension(inputPath) + "_zoomed.webm");

        if (!File.Exists(sidecarPath))
        {
            File.Copy(inputPath, outputPath, overwrite: true);
            return outputPath;
        }

        var recording = await _sidecarReader.ReadAsync(
            sidecarPath,
            cancellationToken);

        await _videoProcessor.ProcessAsync(
            inputPath,
            outputPath,
            recording,
            cancellationToken);

        return outputPath;
    }
}
