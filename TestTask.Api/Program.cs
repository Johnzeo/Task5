
using Microsoft.EntityFrameworkCore;
using Npgsql;
using TestTask.Infrastructure.Data;
using TestTask.Infrastructure.Services;
using TestTask.Infrastructure.VideoProcessing;

var builder = WebApplication.CreateBuilder(args);





builder.Services.AddControllers();
builder.Services.AddEndpointsApiExplorer();
builder.Services.AddSwaggerGen();





var dbHost = Environment.GetEnvironmentVariable("DB_HOST")
    ?? "localhost";

var dbPort = Environment.GetEnvironmentVariable("DB_PORT")
    ?? "5432";

var dbName = Environment.GetEnvironmentVariable("DB_NAME")
    ?? "videos";

var dbUser = Environment.GetEnvironmentVariable("DB_USER")
    ?? "video_user";

var dbPassword = Environment.GetEnvironmentVariable("DB_PASSWORD")
    ?? throw new InvalidOperationException(
        "Environment variable DB_PASSWORD is not configured.");

var connectionStringBuilder = new NpgsqlConnectionStringBuilder
{
    Host = dbHost,
    Port = int.Parse(dbPort),
    Database = dbName,
    Username = dbUser,
    Password = dbPassword
};

var connectionString = connectionStringBuilder.ConnectionString;

builder.Services.AddDbContext<ApplicationDbContext>(options =>
    options.UseNpgsql(connectionString));





builder.Services.AddScoped<FfmpegRunner>();
builder.Services.AddScoped<ZoomSidecarReader>();
builder.Services.AddScoped<ZoomFilterBuilder>();
builder.Services.AddScoped<ZoomVideoProcessor>();
builder.Services.AddScoped<ZoomProcessingService>();





builder.Services.AddScoped<CompanyCsvImportService>();
builder.Services.AddScoped<CompanyProcessingService>();
builder.Services.AddScoped<CompanyExtractionService>();
builder.Services.AddScoped<AddressParserService>();


builder.Services.AddHttpClient<DeepSeekService>(client =>
{
    client.Timeout = TimeSpan.FromSeconds(120);

    client.DefaultRequestHeaders.UserAgent.ParseAdd(
        "TestTask/1.0 (Company Data Extraction)");
});


builder.Services.AddHttpClient<ImpressumFinderService>(client =>
{
    client.Timeout = TimeSpan.FromSeconds(30);

    client.DefaultRequestHeaders.UserAgent.ParseAdd(
        "TestTask/1.0 (Company Impressum Parser)");
});


builder.Services.AddHttpClient<ImpressumContentReader>(client =>
{
    client.Timeout = TimeSpan.FromSeconds(30);

    client.DefaultRequestHeaders.UserAgent.ParseAdd(
        "TestTask/1.0 (Company Impressum Parser)");
});





var app = builder.Build();





using (var scope = app.Services.CreateScope())
{
    var db = scope.ServiceProvider
        .GetRequiredService<ApplicationDbContext>();

    var logger = scope.ServiceProvider
        .GetRequiredService<ILogger<Program>>();

    const int maxAttempts = 30;
    const int delaySeconds = 2;

    var connected = false;

    for (var attempt = 1; attempt <= maxAttempts; attempt++)
    {
        try
        {
            connected = await db.Database.CanConnectAsync();

            if (connected)
            {
                break;
            }
        }
        catch (Exception ex)
        {
            logger.LogWarning(
                ex,
                "Database connection attempt {Attempt}/{MaxAttempts} failed.",
                attempt,
                maxAttempts);
        }

        await Task.Delay(
            TimeSpan.FromSeconds(delaySeconds));
    }

    if (!connected)
    {
        throw new InvalidOperationException(
            "Could not connect to PostgreSQL after multiple attempts.");
    }

    logger.LogInformation(
        "PostgreSQL connection established.");

    await db.Database.MigrateAsync();

    logger.LogInformation(
        "Database migrations applied.");
}





if (app.Environment.IsDevelopment())
{
    app.UseSwagger();
    app.UseSwaggerUI();
}

app.UseStaticFiles();

app.UseRouting();

app.MapControllers();

app.Run();
