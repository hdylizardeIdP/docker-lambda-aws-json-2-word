import numpy as np
import json
import logging
import boto3
import json
from docx import Document
from io import BytesIO

# Set up logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)
#logger.info(f"Received event: {json.dumps(event, indent=2)}")
print('Loading function')

def handler(event, context):
    arr = np.random.randint(0, 10,(3, 3)) 
    print("Received event: " + json.dumps(event, indent=2))
    logger.info(f"Received event: {json.dumps(event, indent=2)}")
    # Extract S3 bucket and file key from the event (e.g., triggered by S3 upload)
    bucket_name = event['Records'][0]['s3']['bucket']['name']
    file_key = event['Records'][0]['s3']['object']['key']
    
    # Download the transcription JSON file from S3
    s3 = boto3.client('s3')
    transcription_data = s3.get_object(Bucket=bucket_name, Key=file_key)
    transcription_json = json.loads(transcription_data['Body'].read().decode('utf-8'))
    
    # Process the transcription data into speech segments
    speech_segments = create_turn_by_turn_segments(transcription_json)
    
    # Generate the Word document
    document = generate_word_document(speech_segments)
    
    # Save the Word document to an S3 bucket
    output_bucket = 'hdy-word-output'
    output_key = f"{file_key.split('.')[0]}.docx"
    output_stream = BytesIO()
    document.save(output_stream)
    output_stream.seek(0)
    s3.put_object(Bucket=output_bucket, Key=output_key, Body=output_stream)
    
    return {
    'statusCode': 200,
    'body': {
        "message": f"Word document saved to s3://{output_bucket}/{output_key}",
        "array": arr.tolist()
    }
}

def create_turn_by_turn_segments(transcription_json):
    # Extract speaker labels and map them to the transcription items
    speaker_segments = transcription_json.get('results', {}).get('speaker_labels', {}).get('segments', [])
    items = transcription_json.get('results', {}).get('items', [])
    
    speech_segments = []
    for segment in speaker_segments:
        # Get the speaker label for this segment
        speaker_label = segment.get('speaker_label', 'unknown')
        
        # Collect words associated with this speaker segment
        segment_start_time = segment.get('start_time')
        segment_end_time = segment.get('end_time')
        segment_text = []
        
        for item in segment.get('items', []):
            # Match the item with the transcription items by start_time
            matching_items = [i for i in items if i.get('start_time') == item.get('start_time')]
            if matching_items:
                word = matching_items[0].get('alternatives', [{}])[0].get('content', '')
                segment_text.append(word)
        
        # Combine the words into a single string
        segment_text = ' '.join(segment_text)
        
        # Add the segment to the speech_segments list
        speech_segments.append({
            'start_time': segment_start_time,
            'end_time': segment_end_time,
            'speaker': speaker_label,
            'content': segment_text
        })
    
    return speech_segments

def generate_word_document(speech_segments):
    document = Document()
    document.add_heading('Transcription', level=1)
    for segment in speech_segments:
        document.add_paragraph(
            f"[{segment['start_time']}-{segment['end_time']}] {segment['speaker']}: {segment['content']}"
        )
    return document