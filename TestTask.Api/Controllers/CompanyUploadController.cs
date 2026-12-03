
using System.Text.Encodings.Web;
using Microsoft.AspNetCore.Mvc;
using TestTask.Infrastructure.Services;

namespace TestTask.Api.Controllers;

[ApiController]
[Route("")]
public class CompanyUploadController : ControllerBase
{
    private readonly CompanyCsvImportService _importService;

    public CompanyUploadController(
        CompanyCsvImportService importService)
    {
        _importService = importService;
    }

    [HttpGet("upload_companies")]
    [Produces("text/html")]
    public IActionResult UploadPage()
    {
        return Content(
            BuildPage(),
            "text/html; charset=utf-8");
    }

    [HttpPost("upload_companies")]
    [Consumes("multipart/form-data")]
    public async Task<IActionResult> Upload(
    IFormFile? file,
    CancellationToken cancellationToken)
    {
        if (file == null || file.Length == 0)
        {
            Response.StatusCode = StatusCodes.Status400BadRequest;

            return Content(
                BuildPage("Выберите CSV-файл для загрузки."),
                "text/html; charset=utf-8");
        }

        if (!string.Equals(
                Path.GetExtension(file.FileName),
                ".csv",
                StringComparison.OrdinalIgnoreCase))
        {
            Response.StatusCode = StatusCodes.Status400BadRequest;

            return Content(
                BuildPage("Допускаются только файлы с расширением .csv."),
                "text/html; charset=utf-8");
        }

        var temporaryFilePath = Path.Combine(
            Path.GetTempPath(),
            $"{Guid.NewGuid():N}.csv");

        try
        {
            await using (var stream = System.IO.File.Create(temporaryFilePath))
            {
                await file.CopyToAsync(
                    stream,
                    cancellationToken);
            }

            var result = await _importService.ImportAsync(
                temporaryFilePath,
                cancellationToken);

            var message =
                $"Импорт завершён успешно. " +
                $"Добавлено: {result.Added}. " +
                $"Обновлено: {result.Updated}. " +
                $"Всего: {result.Total}.";

            return Content(
                BuildPage(message),
                "text/html; charset=utf-8");
        }
        catch (InvalidDataException ex)
        {
            Response.StatusCode = StatusCodes.Status400BadRequest;

            return Content(
                BuildPage(ex.Message),
                "text/html; charset=utf-8");
        }
        finally
        {
            if (System.IO.File.Exists(temporaryFilePath))
            {
                System.IO.File.Delete(temporaryFilePath);
            }
        }
    }

    private static string BuildPage(string? message = null)
    {
        const string template = """
            <!DOCTYPE html>
            <html lang="ru">
            <head>
                <meta charset="UTF-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>Импорт компаний</title>
                <style>
                    body {
                        font-family: Arial, sans-serif;
                        max-width: 700px;
                        margin: 60px auto;
                        padding: 0 20px;
                        color: #222;
                    }

                    h1 {
                        margin-bottom: 25px;
                    }

                    form {
                        padding: 25px;
                        border: 1px solid #ddd;
                        border-radius: 8px;
                    }

                    input {
                        display: block;
                        margin: 20px 0;
                    }

                    button {
                        padding: 10px 20px;
                        cursor: pointer;
                    }

                    .message {
                        margin: 20px 0;
                        padding: 12px;
                        background: #eef6ee;
                        border-radius: 5px;
                    }

                    a {
                        display: inline-block;
                        margin-top: 25px;
                    }
                </style>
            </head>
            <body>
                <h1>Импорт компаний из CSV</h1>

                {{MESSAGE}}

                <form
                    action="/upload_companies"
                    method="post"
                    enctype="multipart/form-data">

                    <label for="file">Выберите CSV-файл:</label>

                    <input
                        type="file"
                        id="file"
                        name="file"
                        accept=".csv"
                        required>

                    <button type="submit">Загрузить и импортировать</button>
                </form>

                <a href="/api/Companies">Открыть список компаний (JSON)</a>
            </body>
            </html>
            """;

        var messageHtml = string.IsNullOrWhiteSpace(message)
            ? string.Empty
            : $"<div class=\"message\">{HtmlEncoder.Default.Encode(message)}</div>";

        return template.Replace("{{MESSAGE}}", messageHtml);
    }
}
