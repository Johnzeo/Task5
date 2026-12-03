
using Microsoft.AspNetCore.Mvc;
using Microsoft.EntityFrameworkCore;
using TestTask.Infrastructure.Data;
using TestTask.Infrastructure.VideoProcessing;

namespace TestTask.Api.Controllers;

[ApiController]
[Route("zoom")]
public class ZoomController : ControllerBase
{
    private readonly ZoomProcessingService _processingService;
    private readonly ApplicationDbContext _context;
    private readonly IWebHostEnvironment _environment;

    public ZoomController(
        ZoomProcessingService processingService,
        ApplicationDbContext context,
        IWebHostEnvironment environment)
    {
        _processingService = processingService;
        _context = context;
        _environment = environment;
    }

    [HttpPost("process")]
    public async Task<IActionResult> Process(
        [FromQuery] string fileName,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(fileName) ||
            Path.GetFileName(fileName) != fileName)
        {
            return BadRequest("Invalid file name.");
        }

        string inputPath = Path.Combine(
            _environment.ContentRootPath,
            "uploads",
            fileName);

        if (!System.IO.File.Exists(inputPath))
            return NotFound("Video not found.");

        string fullInputPath = Path.GetFullPath(inputPath);

        try
        {
            var video = await _context.Videos
                .FirstOrDefaultAsync(
                    v => v.FilePath == fullInputPath,
                    cancellationToken);

            if (video == null)
            {
                return NotFound(
                    "Video record was not found in the database.");
            }

            string outputPath = await _processingService.ProcessAsync(
                fullInputPath,
                cancellationToken);

            string outputFileName = Path.GetFileName(outputPath);

            string videoUrl =
                $"{Request.Scheme}://{Request.Host}/media/{outputFileName}";

            video.FilePath = outputPath;
            video.VideoUrl = videoUrl;
            video.UpdatedAt = DateTime.UtcNow;

            await _context.SaveChangesAsync(cancellationToken);

            return Ok(new
            {
                message = "Video processing completed.",
                fileName = outputFileName,
                url = $"/media/{outputFileName}"
            });
        }
        catch (FileNotFoundException ex)
        {
            return NotFound(ex.Message);
        }
        catch (Exception ex)
        {
            return Problem(
                title: "Video processing failed.",
                detail: ex.Message,
                statusCode: StatusCodes.Status500InternalServerError);
        }
    }
}
